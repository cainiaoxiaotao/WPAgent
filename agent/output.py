"""统一输出/日志管理器 — console.print 追加模式 + AgentRun readable.log。

不依赖 rich.Live，所有内容通过 console.print() 直接追加到终端。
工具进度使用 \r spinner（线程），不与主输出竞争。

用法：
    from agent.output import init_output, info, tool, detail, plan, step

    init_output("data/logs")

    info("正在检查环境...")
    step(3, 10, "in_progress", "生成 namelist")
"""

from __future__ import annotations

import atexit
import builtins
import contextvars
import inspect
import json
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from rich.console import Console, RenderableType
from rich.markdown import Markdown
from rich.panel import Panel
from rich.text import Text
from rich import box
from prompt_toolkit.history import InMemoryHistory


_ORIGINAL_PRINT = builtins.print
_PRINT_PATCHED = False


def _render_print_message(*args, sep: str = " ", end: str = "\n") -> str:
    """把 print 参数渲染成一行 readable.log 文本。"""
    text = sep.join(str(arg) for arg in args)
    if end and end != "\n":
        text += end
    return text.rstrip("\n")


def _patch_print_for_readable_log():
    """让普通 print() 在 AgentRun 绑定期间也写入 readable.log。"""
    global _PRINT_PATCHED
    if _PRINT_PATCHED:
        return

    def _wpagent_print(*args, **kwargs):
        _ORIGINAL_PRINT(*args, **kwargs)
        target_file = kwargs.get("file")
        if target_file not in (None, sys.stdout, sys.stderr):
            return
        om = _output_manager
        if om is None:
            return
        sep = kwargs.get("sep", " ")
        end = kwargs.get("end", "\n")
        om.write_print_log(_render_print_message(*args, sep=sep, end=end))

    builtins.print = _wpagent_print
    _PRINT_PATCHED = True

# ── 日志时间戳 ──────────────────────────────────────────────────────────────


def _ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


# ── UTF-8 终端流（绕过 Windows GBK 编码器） ─────────────────────────────


class _TerminalStream:
    """包装 sys.stdout.buffer，始终以 UTF-8 写入终端。"""
    def write(self, s: str):
        sys.stdout.buffer.write(s.encode("utf-8", errors="replace"))

    def flush(self):
        sys.stdout.buffer.flush()

    def isatty(self) -> bool:
        return sys.stdout.isatty()

    @property
    def encoding(self) -> str:
        return "utf-8"


# ── 数据模型 ────────────────────────────────────────────────────────────────


@dataclass
class ToolNode:
    """一个批处理工具的状态（用于日志）。"""
    name: str
    status: str = "running"
    details: list[str] = field(default_factory=list)
    start_time: float = 0.0
    elapsed: float = 0.0
    error: str = ""


@dataclass
class StepNode:
    """一步任务的状态（用于日志）。"""
    num: int
    total: int
    note: str = ""
    status: str = "pending"
    tools: list[ToolNode] = field(default_factory=list)


# ── 步骤/工具图标 ───────────────────────────────────────────────────────────

_STEP_ICON = {"completed": "●", "in_progress": "⏳", "failed": "✗", "skipped": "—", "pending": "·"}
_STEP_STYLE = {"completed": "green", "failed": "red", "skipped": "yellow", "in_progress": "cyan", "pending": "dim"}


# ── Spinner 字符 ────────────────────────────────────────────────────────────

_SPINNER_CHARS = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

_TERMINAL_FIELD_HIGHLIGHTS = (
    (re.compile(r"(action=skill_read)(?=\s|$)"), "bold bright_cyan"),
    (re.compile(r"(skills=(?:\[[^\]]*\]|\"[^\"]*\"|\S+))"), "bold bright_magenta"),
)


def _append_highlighted_fields(rendered: Text, text: str, default_style: str = "") -> None:
    """追加一段文本，并对少量关键键值字段做终端高亮。"""
    matches: list[tuple[int, int, str]] = []
    for pattern, style in _TERMINAL_FIELD_HIGHLIGHTS:
        for match in pattern.finditer(text):
            matches.append((match.start(1), match.end(1), style))
    matches.sort(key=lambda item: item[0])

    cursor = 0
    for start, end, style in matches:
        if start < cursor:
            continue
        if start > cursor:
            rendered.append(text[cursor:start], style=default_style)
        rendered.append(text[start:end], style=style)
        cursor = end
    if cursor < len(text):
        rendered.append(text[cursor:], style=default_style)


def _format_terminal_text(message: str, default_style: str = "") -> Text:
    """按行格式化终端日志：标签顶格并标绿，普通行缩进两格。"""
    rendered = Text()
    for index, line in enumerate(message.split("\n")):
        if index:
            rendered.append("\n")

        candidate = line.lstrip()
        tag_end = candidate.find("]") if candidate.startswith("[") else -1
        is_tagged = 1 < tag_end <= 80
        if is_tagged:
            rendered.append(candidate[:tag_end + 1], style="green")
            _append_highlighted_fields(rendered, candidate[tag_end + 1:], default_style)
        else:
            rendered.append(f"  {line}", style=default_style)
    return rendered


# ── OutputManager ───────────────────────────────────────────────────────────


class OutputManager:
    """统一输出管理器 — console.print 追加输出 + 线程 spinner。

    所有方法通过 console.print() 直接输出到终端，append-only。
    工具等待期间用独立的 \r spinner 线程动画。
    """

    def __init__(self, log_dir: str = ""):
        self._log_dir = Path(log_dir) if log_dir else Path.cwd() / "data" / "logs"
        self._log_dir.mkdir(parents=True, exist_ok=True)
        self._readable_log_file: contextvars.ContextVar[Path | None] = (
            contextvars.ContextVar("wpagent_readable_log_file", default=None)
        )
        self._readable_log_start_ts: contextvars.ContextVar[float] = (
            contextvars.ContextVar("wpagent_readable_log_start_ts", default=0.0)
        )

        # ── 步骤/工具日志状态 ──────────────────────────────────────────
        self._steps: list[StepNode] = []
        self._batch_tool: ToolNode | None = None

        # ── Rich Console（通过 _TerminalStream 绕过 GBK） ──────────────
        self._console = Console(
            file=_TerminalStream(),
            force_terminal=True,
            highlight=False,
            markup=False,
        )

        # ── Spinner 线程 ──────────────────────────────────────────────
        self._spinner_thread: threading.Thread | None = None
        self._spinner_stop = threading.Event()
        self._spinner_label = ""

        # ── 欢迎面板是否已显示 ────────────────────────────────────────
        self._welcome_shown = False

    # ── Spinner 管理 ─────────────────────────────────────────────────────

    def _spinner_loop(self):
        """spinner 线程函数：\r 原地刷新单行动画。"""
        i = 0
        while not self._spinner_stop.is_set():
            ch = _SPINNER_CHARS[i % len(_SPINNER_CHARS)]
            line = f"\r  {ch} {self._spinner_label}"
            sys.stdout.buffer.write(line.encode("utf-8", errors="replace"))
            sys.stdout.flush()
            time.sleep(0.1)
            i += 1

    def _clear_spinner_line(self):
        """清除 spinner 行（\r 到行首 + 清除行）。"""
        sys.stdout.buffer.write(b"\r\033[K")
        sys.stdout.flush()

    def start_spinner(self, msg: str = "AI 思考中..."):
        """保留接口但不再显示等待动画，避免误导运行阶段。"""
        return

    def stop_spinner(self):
        """停止历史 spinner 线程并清除可能残留的行。"""
        if self._spinner_thread and self._spinner_thread.is_alive():
            self._spinner_stop.set()
            self._spinner_thread.join(timeout=1.0)
            self._spinner_thread = None
            self._clear_spinner_line()

    # ── 输出前确保 spinner 已停止 ─────────────────────────────────────────

    def _prep_output(self):
        """输出前调用：确保 spinner 已停止，防止 \r 干扰。"""
        if self._spinner_thread and self._spinner_thread.is_alive():
            self._spinner_stop.set()
            self._spinner_thread.join(timeout=1.0)
            self._spinner_thread = None
            self._clear_spinner_line()

    # ── 文件日志 ─────────────────────────────────────────────────────────

    def _write_log(self, msg: str):
        log_file = self._readable_log_file.get()
        if log_file is None:
            return
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(msg + "\n")
        except OSError:
            pass

    def write_print_log(self, msg: str):
        """把普通 print() 输出追加到当前 AgentRun/readable.log。"""
        if not msg:
            return
        self._write_log(f"  {_ts()} [PRINT] {msg}")

    def bind_agent_run_log(
        self,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
        title: str = "",
    ) -> tuple[contextvars.Token, contextvars.Token]:
        """把当前执行上下文的文本日志绑定到 AgentRun/readable.log。"""
        from app.common.state import StateManager

        log_file = StateManager._resolve(
            project_id,
            "conversations",
            conversation_id,
            "agent_runs",
            agent_run_id,
            "readable.log",
        )
        file_token = self._readable_log_file.set(log_file)
        start_token = self._readable_log_start_ts.set(time.time())
        sep = "=" * 88
        self._write_log(
            f"{sep}\n"
            f"  WPAgent AgentRun 开始  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"  project_id: {project_id}\n"
            f"  conversation_id: {conversation_id}\n"
            f"  agent_run_id: {agent_run_id}\n"
            f"  输入摘要: {title}\n"
            f"{sep}\n"
        )
        return file_token, start_token

    def bind_readable_log(
        self,
        log_file: str | Path,
        title: str = "",
    ) -> tuple[contextvars.Token, contextvars.Token]:
        """Bind readable output to an explicit path for non-AgentRun callers."""
        resolved = Path(log_file).resolve()
        file_token = self._readable_log_file.set(resolved)
        start_token = self._readable_log_start_ts.set(time.time())
        sep = "=" * 88
        self._write_log(
            f"{sep}\n"
            f"  WPAgent 可读日志开始  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"  运行说明: {title}\n"
            f"{sep}\n"
        )
        return file_token, start_token

    def unbind_agent_run_log(self, token: tuple[contextvars.Token, contextvars.Token]):
        """结束当前执行上下文的 readable.log 绑定。"""
        file_token, start_token = token
        start_ts = self._readable_log_start_ts.get()
        if start_ts:
            elapsed = time.time() - start_ts
            self._write_log(f"\n══ AgentRun 结束 ({elapsed:.0f}s) ══\n")
        self._readable_log_start_ts.reset(start_token)
        self._readable_log_file.reset(file_token)

    def unbind_readable_log(
        self,
        token: tuple[contextvars.Token, contextvars.Token],
    ) -> None:
        """Finish an explicit readable log binding."""
        file_token, start_token = token
        start_ts = self._readable_log_start_ts.get()
        if start_ts:
            elapsed = time.time() - start_ts
            self._write_log(f"\n== 可读日志结束 ({elapsed:.0f}s) ==\n")
        self._readable_log_start_ts.reset(start_token)
        self._readable_log_file.reset(file_token)

    # ── 公共 API：输出方法 ───────────────────────────────────────────────
    #
    #   每个方法都会：
    #     1. _prep_output() 停止 spinner
    #     2. console.print() 直接追加到终端
    #     3. _write_log() 写入日志文件
    #

    def show_welcome(self):
        if self._welcome_shown:
            return
        self._welcome_shown = True
        self._prep_output()
        panel = Panel(
            Text(
                "\n"
                "  WPAgent — AI 驱动的 WRF/PALM 气象模拟智能体\n"
                "\n"
                "  · 自然语言描述需求，自动拆解为执行步骤\n"
                "  · 智能生成 namelist 配置，支持多层嵌套网格\n"
                "  · 自动管理远程服务器：数据上传、WPS/WRF 运行、结果下载\n"
                "  · 知识库辅助决策 + 自动错误诊断与修复\n",
                style="bright_white",
            ),
            title="WPAgent",
            border_style="green",
            box=box.ROUNDED,
        )
        self._console.print(panel)

    def info(self, msg: str, log_msg: str | None = None):
        """输出提示信息，并允许 readable.log 保存更完整的版本。"""
        self._prep_output()
        self._console.print(_format_terminal_text(msg))
        self._write_log(f"  {_ts()} [INFO] {log_msg if log_msg is not None else msg}")

    def success(self, msg: str):
        self._prep_output()
        self._console.print(_format_terminal_text(msg, "green"))
        self._write_log(f"  {_ts()} [OK] {msg}")

    def warn(self, msg: str):
        self._prep_output()
        self._console.print(_format_terminal_text(msg, "yellow"))
        self._write_log(f"  {_ts()} [WARN] {msg}")

    def error(self, msg: str):
        self._prep_output()
        self._console.print(_format_terminal_text(msg, "red"))
        self._write_log(f"  {_ts()} [ERROR] {msg}")

    def user_input(self, msg: str):
        """记录用户输入并回显到终端。"""
        self._prep_output()
        self._console.print(
            _format_terminal_text(f">  {msg}", "bold bright_white")
        )
        self._write_log(f"  {_ts()} [USER] {msg}")

    def ai_response(self, msg: str):
        self._prep_output()
        try:
            self._console.print(Markdown(msg))
        except Exception:
            self._console.print(Text(f"\n{msg}\n"))
        self._write_log(f"\n[AI] {msg}\n")

    def plan(self, msg: str):
        self._prep_output()
        self._console.print(_format_terminal_text(msg, "blue"))
        self._write_log(f"  {_ts()} [PLAN] {msg}")

    def _emit_tool_message(self, message: str, style: str):
        """将同一条工具日志同步输出到终端和 readable.log。"""
        self._console.print(_format_terminal_text(message, style))
        self._write_log(f"  {_ts()} {message}")

    def tool(self, name: str, detail_text: str | None = None):
        """简单的工具日志（不通过 log_tool 装饰器时的备选）。"""
        self._prep_output()
        self._emit_tool_message(f"[TOOL] {name}", "cyan")
        if detail_text:
            self._emit_tool_message(
                f"[TOOL_DETAIL] {name}: {detail_text}",
                "bright_black",
            )

    def detail(self, msg: str):
        """只写日志，不输出到终端。"""
        self._write_log(f"  {_ts()} [DETAIL] {msg}")

    def debug(self, msg: str):
        """只写日志，不输出到终端。"""
        self._write_log(f"  {_ts()} [DEBUG] {msg}")

    # ── 工具批处理（被 log_tool 装饰器调用） ────────────────────────────

    def start_tool(self, name: str, arguments: str = ""):
        """记录一次工具调用开始。"""
        self._prep_output()
        t = ToolNode(name=name, status="running", start_time=time.time())
        self._batch_tool = t
        self._emit_tool_message(f"[TOOL_START] {name}{arguments}", "cyan")

    def add_tool_detail(self, name: str, detail_text: str):
        """向当前工具追加详情行。"""
        if self._batch_tool and self._batch_tool.name == name:
            self._prep_output()
            self._batch_tool.details.append(detail_text)
            self._emit_tool_message(
                f"[TOOL_DETAIL] {name}: {detail_text}",
                "bright_black",
            )

    def complete_tool(self, name: str):
        """完成当前工具批。"""
        if self._batch_tool and self._batch_tool.name == name:
            self._prep_output()
            self._batch_tool.status = "completed"
            self._batch_tool.elapsed = time.time() - self._batch_tool.start_time
            if self._steps and self._steps[-1].status == "in_progress":
                self._steps[-1].tools.append(self._batch_tool)
            message = (
                f"[TOOL_END] {name} "
                f"duration={self._batch_tool.elapsed:.1f}s"
            )
            self._batch_tool = None
            self._emit_tool_message(message, "green")

    def fail_tool(self, name: str, error: str):
        """标记当前工具批为失败。"""
        if self._batch_tool and self._batch_tool.name == name:
            self._prep_output()
            self._batch_tool.status = "failed"
            self._batch_tool.error = error
            self._batch_tool.elapsed = time.time() - self._batch_tool.start_time
            if self._steps and self._steps[-1].status == "in_progress":
                self._steps[-1].tools.append(self._batch_tool)
            message = (
                f"[TOOL_ERROR] {name} "
                f"duration={self._batch_tool.elapsed:.1f}s error={error}"
            )
            self._batch_tool = None
            self._emit_tool_message(message, "red")

    # ── 步骤状态 ─────────────────────────────────────────────────────────

    def step(self, num: int, total: int, status: str, note: str = ""):
        """更新步骤状态，自动打印状态行。"""
        while len(self._steps) < num:
            idx = len(self._steps)
            self._steps.append(StepNode(idx + 1, total, "", "pending"))

        idx = num - 1
        was_in_progress = self._steps[idx].status == "in_progress"
        self._steps[idx].status = status
        self._steps[idx].note = note
        self._steps[idx].total = total

        # 步骤结束时关闭挂起的工具批
        if status in ("completed", "failed", "skipped") and was_in_progress:
            if self._batch_tool and self._batch_tool.status == "running":
                self._batch_tool.status = "completed"
                self._batch_tool.elapsed = time.time() - self._batch_tool.start_time
                self._steps[idx].tools.append(self._batch_tool)
                self._batch_tool = None

        self._prep_output()
        icon = _STEP_ICON.get(status, "·")
        style = _STEP_STYLE.get(status, "default")
        self._console.print(
            _format_terminal_text(f"{icon} {num}/{total}  {note}", style)
        )
        self._write_log(f"  {_ts()} [STEP] {num}/{total} {status}{' — ' + note if note else ''}")


# ── 工具特定格式器（原样保留，用于日志和显示） ──────────────────────────

_TOOL_FORMATTERS: dict[str, callable] = {}


def _safe_str(v) -> str:
    return str(v) if v is not None else ""


def _reg(name: str):
    def dec(fn):
        _TOOL_FORMATTERS[name] = fn
        return fn
    return dec


@_reg("预检远程环境")
def _fmt_remote_env(data: dict) -> tuple[list[str], str]:
    items = data.get("check_items") or data
    details = []
    era5 = items.get("era5_data", {})
    files = era5.get("total_files", 0)
    if files:
        line = f"ERA5 数据：{files} 个文件"
        iv = era5.get("detected_interval_seconds")
        if iv:
            line += f"，{iv//3600}h 间隔"
        nl = era5.get("num_metgrid_levels", "")
        if nl and nl != "N/A":
            line += f"，{nl.split()[0]} 层"
        details.append(line)
    vtable = items.get("vtable", {})
    v_cur = _safe_str(vtable.get("current", ""))
    details.append(f"VTable{' 已就绪' if 'Vtable' in v_cur else ' 缺失'}")
    wps = items.get("wps_executables", {})
    wps_ok = sum(1 for v in wps.values() if v == "OK")
    details.append(f"WPS：{wps_ok}/{len(wps)} 就绪")
    wrf_dir = items.get("wrf_run_dir", {})
    wrf_ok = sum(1 for v in wrf_dir.values() if "MISSING" not in str(v))
    wrf_total = len(wrf_dir)
    details.append(f"WRF：{wrf_ok}/{wrf_total} 就绪" if wrf_total else "WRF：未检测")
    disk = _safe_str(items.get("disk_space", ""))
    if disk:
        parts = disk.split()
        if len(parts) >= 4:
            details.append(f"磁盘：{parts[3]} 可用（共 {parts[1]}）")
        else:
            details.append(f"磁盘：{disk}")
    return details, ""


@_reg("生成 namelist")
def _fmt_generate_namelist(data: dict) -> tuple[list[str], str]:
    details = []
    config_dirs = data.get("config_dirs", {})
    for config_type, config_dir in config_dirs.items():
        details.append(f"{config_type}：{config_dir}")
    files = data.get("files", [])
    if files:
        details.append(f"文件：{'  '.join('✓ ' + f for f in files)}")
    params = data.get("params_used", {})
    md = params.get("max_dom", 1)
    dx = params.get("dx", [])
    if isinstance(dx, list) and len(dx) > 0:
        res_list = []
        for i, d in enumerate(dx[:md]):
            km = int(d) // 1000
            res_list.append(f"d0{i+1}({km}km)" if km >= 1 else f"d0{i+1}({int(d)}m)")
        details.append(f"分辨率：{'  '.join(res_list)}")
    up = data.get("unresolved_placeholders")
    if up:
        details.append(f"⚠ 未解析占位符：{up}")
    return details, ""


@_reg("校验 namelist 配置")
def _fmt_validate_namelist(data: dict) -> tuple[list[str], str]:
    details = []
    errors = [
        f"{item.get('category', 'validation')}: {item.get('message', item)}"
        if isinstance(item, dict)
        else str(item)
        for item in data.get("errors", [])
    ]
    warnings = [
        f"{item.get('category', 'validation')}: {item.get('message', item)}"
        if isinstance(item, dict)
        else str(item)
        for item in data.get("warnings", [])
    ]
    if not errors and not warnings:
        details.append("全部校验项通过")
    for e in errors:
        details.append(f"✗ {e}")
    for w in warnings:
        details.append(f"⚠ {w}")
    error = ""
    if not data.get("valid", True):
        error = f"{len(errors)} 项校验失败，{len(warnings)} 项警告"
    return details, error


@_reg("运行 WRF 模拟")
def _fmt_run_wrf(data: dict) -> tuple[list[str], str]:
    details = []
    phases = data.get("phase_status", {})
    for pname, pstatus in phases.items():
        normalized = str(pstatus).lower()
        icon = "✓" if normalized in ("ok", "done", "succeeded", "completed", "pass", "passed") else "✗"
        details.append(f"{icon} {pname}")
    domains = data.get("domains", [])
    if domains:
        d_icons = "  ".join(f"d0{d} ✓" if d else f"d0{d}" for d in domains)
        details.append(f"输出：{d_icons}（共 {data.get('wrfout_count', 0)} 个 wrfout）")
    msg = data.get("message", "")
    if msg:
        details.append(msg)
    error = ""
    if data.get("status") == "failed":
        error = data.get("error", "WRF 模拟失败")
    return details, error


@_reg("检查 WRF 作业状态")
def _fmt_check_wrf_job(data: dict) -> tuple[list[str], str]:
    details = []
    status = data.get("status", "unknown")
    if status == "running":
        details.append("WRF 正在运行，尚无 wrfout 输出")
    elif status == "running_with_output":
        details.append(f"WRF 正在运行，已生成 {data.get('wrfout_count', 0)} 个 wrfout")
    elif status == "completed":
        details.append(f"WRF 已完成，共 {data.get('wrfout_count', 0)} 个 wrfout")
    elif status == "crashed":
        sigs = data.get("crash_signatures", [])
        if sigs:
            details.append(f"检测到崩溃特征：{'  '.join(sigs)}")
        error = "WRF 已崩溃"
        return details, error
    hint = data.get("hint", "")
    if hint:
        details.append(f"提示：{hint}")
    return details, ""


@_reg("收集 WRF 输出")
def _fmt_collect_wrf_outputs(data: dict) -> tuple[list[str], str]:
    details = []
    if data.get("status") == "ok":
        details.append(f"下载完成：{data.get('downloaded', 0)}/{data.get('total_remote', 0)} 个文件")
        output_dir = data.get("output_dir", "")
        if output_dir:
            details.append(f"路径：{output_dir}")
        files = data.get("files", [])
        wrfouts = [f for f in files if "wrfout" in f]
        others = [f for f in files if "wrfout" not in f]
        for f in wrfouts[:6]:
            details.append(f"  {f}")
        for f in others[:4]:
            details.append(f"  {f}")
        if len(files) > 10:
            details.append(f"  ... 共 {len(files)} 个文件")
    return details, ""


@_reg("提取指标")
def _fmt_extract_metrics(data: dict) -> tuple[list[str], str]:
    def _pa_to_hpa(value):
        try:
            return round(float(value) / 100.0, 2)
        except (TypeError, ValueError):
            return value

    details = []
    domains = data.get("domains", {})
    if domains:
        for dkey, dval in domains.items():
            dims = dval.get("dimensions") or dval.get("grid", {})
            surface = dval.get("surface", {})
            t2 = surface.get("T2", {})
            wspd = surface.get("WSPD10", {}) or surface.get("wind_speed", {})
            psfc = surface.get("PSFC", {})
            time_steps = dval.get("time_steps", "?")
            line = (
                f"{dkey}（{dims.get('west_east', '?')}×"
                f"{dims.get('south_north', '?')} 网格，{time_steps} 个时次）"
            )
            details.append(line)
            if t2:
                tmin = t2.get("min", "")
                tmax = t2.get("max", "")
                tmean = t2.get("mean", "")
                details.append(f"  T2：{tmin} ~ {tmax}（均值 {tmean}）")
            if wspd:
                details.append(
                    f"  风速：{wspd.get('min', '?')} ~ "
                    f"{wspd.get('max', '?')} m/s"
                    f"（均值 {wspd.get('mean', '?')}，"
                    f"标准差 {wspd.get('std', '?')}）"
                )
            if psfc:
                pmin = _pa_to_hpa(psfc.get("min", "?"))
                pmax = _pa_to_hpa(psfc.get("max", "?"))
                details.append(f"  气压：{pmin} ~ {pmax} hPa")
    return details, ""


@_reg("护栏检查")
def _fmt_guard_check(data: dict) -> tuple[list[str], str]:
    details = []
    checks = data.get("checks", data.get("results", {}))
    if isinstance(checks, dict):
        for name, result in checks.items():
            icon = "✓" if result.get("passed", result.get("status") == "ok") else "✗"
            msg = result.get("message", result.get("detail", name))
            details.append(f"{icon} {msg}")
    elif isinstance(checks, list):
        for c in checks:
            icon = "✓" if c.get("passed", True) else "✗"
            msg = c.get("message", c.get("name", str(c)[:80]))
            details.append(f"{icon} {msg}")
    for key, icon in [("errors", "✗"), ("warnings", "⚠")]:
        items = data.get(key, [])
        if isinstance(items, list):
            for item in items:
                details.append(f"{icon} {item}")
    error = ""
    if not data.get("valid", True) and data.get("errors"):
        error = f"{len(data.get('errors', []))} 项检查未通过"
    return details, error


@_reg("需求检查")
def _fmt_requirement_check(data: dict) -> tuple[list[str], str]:
    details = []
    errors = data.get("errors", [])
    if data.get("passed", False):
        details.append("需求通过：全部检查满足")
    else:
        details.append(f"需求未通过：{len(errors)} 项检查失败")
    missing = data.get("missing", [])
    unreadable = data.get("unreadable", [])
    for m in missing:
        details.append(f"✗ {m}：wrfout 文件缺失")
    for u in unreadable:
        details.append(f"✗ {u}：wrfout 不可读")
    error = ""
    if not data.get("passed", True):
        error = f"{len(errors)} 项需求未满足"
    return details, error


@_reg("生成图表")
def _fmt_generate_plots(data: dict) -> tuple[list[str], str]:
    from agent.tools.wrf.plot_prompts import PLOT_INDEX
    details = []
    mode = data.get("mode", "catalog")
    prompts = data.get("prompts", {})
    summary = data.get("wrfout_summary", {})

    if mode == "recommend":
        recs = data.get("recommendations", [])
        details.append(f"推荐 {len(recs)} 张图：")
        for r in recs:
            details.append(f"  · {r['name']}（{r['cat']}）")
    elif mode == "interactive":
        if data.get("category"):
            plots = data.get("plots", [])
            details.append(f"分类「{data['category']}」共 {len(plots)} 种图：")
            for p in plots:
                info = PLOT_INDEX.get(p["id"], {})
                details.append(f"  · {p['name']}")
            details.append(f"含 {len(prompts)} 个完整提示词")
        else:
            cats = data.get("categories", [])
            details.append("可选分类：")
            for c in cats:
                details.append(f"  · {c['cat']}（{c['count']} 种图）")
    elif mode == "catalog":
        cats = data.get("catalog", [])
        details.append(f"共 {len(prompts)} 种图，按分类组织：")
        for c in cats:
            names = [p["name"] for p in c["plots"]]
            details.append(f"  {c['category']}（{c['count']}）：{'、'.join(names)}")

    # wrfout info
    domains = summary.get("domains", [])
    if domains and mode in ("recommend", "catalog"):
        vars_list = summary.get("detected_vars", [])
        details.append(f"域：{domains}  |  变量：{', '.join(vars_list[:8])}{'...' if len(vars_list)>8 else ''}")
    if data.get("era5_available"):
        details.append("✓ ERA5 数据可用，提示词已包含跨源对比说明")

    error = ""
    if data.get("status") == "failed":
        error = "绘图建议生成失败"
        details.append(f"原因：{data.get('error', '未知')}")
    return details, error


@_reg("验证 WRF 输出")
def _fmt_validate_wrf(data: dict) -> tuple[list[str], str]:
    details = []
    domains = data.get("domains", data.get("results", {}))
    if isinstance(domains, dict):
        for dkey, dval in domains.items():
            exists = dval.get("exists", dval.get("status") == "ok")
            size = dval.get("size", dval.get("size_mb", ""))
            icon = "✓" if exists else "✗"
            sz = f"（{size}）" if size else ""
            details.append(f"{icon} {dkey}{sz}")
    error = ""
    for d in domains.values() if isinstance(domains, dict) else []:
        if not d.get("exists", True):
            error = "部分 wrfout 文件缺失"
            break
    return details, error


@_reg("应用参数修改")
def _fmt_apply_changes(data: dict) -> tuple[list[str], str]:
    details = []
    changes = data.get("changes", [])
    if changes:
        status = data.get("status")
        if status == "applied":
            details.append(f"{len(changes)} 项修改已应用")
        elif status == "requires_regeneration":
            details.append(f"{len(changes)} 项修改需要重新生成完整配置")
        else:
            details.append(f"{len(changes)} 项修改被拒绝")
        for c in changes:
            param = c.get("parameter", c.get("param", ""))
            old = c.get("old_value", c.get("original", ""))
            new = c.get("new_value", c.get("value", ""))
            if old:
                details.append(f"  {param} = {old}  ← 原来")
                details.append(f"  {param} = {new}  ← 修改")
            else:
                details.append(f"  {param} = {new}")
    errors = data.get("errors", [])
    for e in errors:
        details.append(f"✗ {e}")
    warnings = data.get("warnings", [])
    for w in warnings:
        details.append(f"⚠ {w}")
    if data.get("status") == "requires_regeneration":
        parameters = data.get("affected_parameters", [])
        if parameters:
            details.append(f"需重生成参数：{', '.join(parameters)}")
        if data.get("reason"):
            details.append(str(data["reason"]))
    error = ""
    if data.get("status") in ("rejected",):
        error = "修改被拒绝"
    return details, error


@_reg("检查 wrfout")
def _fmt_inspect_wrfout(data: dict) -> tuple[list[str], str]:
    if data.get("status") in {"failed", "error"}:
        return [f"错误：{data.get('error', 'wrfout 检查失败')}"], ""
    details = []
    details.append(f"文件：{data.get('file', '?')}（{data.get('size_readable', '?')}）")
    if data.get("resolved_path"):
        details.append(f"路径：{data['resolved_path']}")
    dims = data.get("dimensions", {})
    if dims:
        dim_str = "  ".join(f"{k}({v})" for k, v in dims.items())
        details.append(f"维度：{dim_str}")
    found = data.get("key_vars_found", [])
    if found:
        details.append(f"关键变量：{'  '.join(found)}")
    lat = data.get("lat_range", [])
    lon = data.get("lon_range", [])
    if lat and lon:
        details.append(f"范围：lat {lat[0]:.2f}~{lat[1]:.2f}°N, lon {lon[0]:.2f}~{lon[1]:.2f}°E")
    return details, ""


@_reg("列出 WRF 运行")
def _fmt_list_wrf_runs(data: dict) -> tuple[list[str], str]:
    details = []
    wrf_runs = data.get("wrf_runs", [])
    if not wrf_runs:
        details.append("无 WRF 运行目录")
        return details, ""
    details.append(f"共 {len(wrf_runs)} 个 WRF 运行目录")
    for t in wrf_runs:
        name = t.get("name", "")
        nfiles = t.get("files", 0)
        size = t.get("size", "")
        wrfout = t.get("wrfout_files", 0)
        details.append(f"  {name}：{nfiles} 文件，{size}，{wrfout} wrfout")
    return details, ""


@_reg("清理 WRF 运行")
def _fmt_cleanup_wrf_runs(data: dict) -> tuple[list[str], str]:
    details = []
    if data.get("dry_run"):
        details.append(f"模拟运行：可删除 {data.get('to_delete', 0)} 个 WRF 运行目录")
    else:
        details.append(f"已删除 {data.get('to_delete', 0)} 个 WRF 运行目录")
    freed = data.get("freed_space", "")
    if freed:
        details.append(f"释放磁盘空间：{freed}")
    msg = data.get("message", "")
    if msg:
        details.append(msg)
    return details, ""


@_reg("诊断 rsl 日志")
def _fmt_diagnose_rsl(data: dict) -> tuple[list[str], str]:
    details = []
    total = data.get("total_lines", 0)
    details.append(f"共 {total} 行日志")
    cfl = data.get("cfl_count", 0)
    cfl_domains = data.get("cfl_domains")
    if cfl > 0:
        d_str = f"（{cfl_domains}）" if cfl_domains else ""
        details.append(f"⚠ CFL 警告 {cfl} 次{d_str}")
    findings = data.get("findings", [])
    for f in findings:
        sig = f.get("signature", "")
        sug = f.get("suggestion", "")
        details.append(f"✗ {sig}")
        if sug:
            details.append(f"  建议：{sug}")
    summary = data.get("summary", "")
    if summary:
        details.append(summary)
    has_fatal = any(f.get("signature") in ("分段错误", "FATAL 错误") for f in findings)
    error = ""
    if has_fatal:
        error = "检测到致命错误"
    return details, error


@_reg("查询知识库")
def _fmt_query_knowledge(data: dict) -> tuple[list[str], str]:
    details = []
    if data.get("found"):
        topic = data.get("topic", "?")
        source = data.get("source", "")
        details.append(f"主题：{topic}")
        details.append(f"来源：{source}")
    else:
        details.append(f"未找到主题「{data.get('topic', '')}」的相关知识")
        avail = data.get("available_topics", [])
        if avail:
            details.append(f"可用主题：{'  '.join(avail[:8])}")
    return details, ""


@_reg("搜索知识库")
def _fmt_search_knowledge(data: dict) -> tuple[list[str], str]:
    details = []
    count = data.get("match_count", 0)
    kw = data.get("keyword", "")
    details.append(f"关键词：{kw}")
    if count > 0:
        details.append(f"找到 {count} 条结果")
        for r in data.get("results", [])[:6]:
            details.append(f"  {r.get('file', '?')}（{len(r.get('matches', []))} 处）")
    return details, ""


@_reg("写入经验")
def _fmt_write_experience(data: dict) -> tuple[list[str], str]:
    details = []
    if data.get("status") == "saved":
        details.append(f"已保存：{data.get('file', '?')}")
    return details, ""


@_reg("列出知识库")
def _fmt_list_knowledge(data: dict) -> tuple[list[str], str]:
    details = []
    count = data.get("total_count", 0)
    details.append(f"知识库共 {count} 篇文档")
    topics = data.get("topics", [])
    if topics:
        cats = {}
        for t in topics:
            cat = t.get("topic", "").split("/")[0]
            cats[cat] = cats.get(cat, 0) + 1
        cat_str = "  ".join(f"{k}（{v} 篇）" for k, v in sorted(cats.items()))
        details.append(f"分类：{cat_str}")
    return details, ""


@_reg("检查数据源")
def _fmt_check_data_source(data: dict) -> tuple[list[str], str]:
    details = []
    action = data.get("action_needed", "none")
    status = data.get("status", "ok")
    if status == "ok" and action == "none":
        details.append("数据已就绪，无需操作")
    elif action == "upload":
        details.append("数据需要上传到远程服务器")
    elif action == "download":
        details.append("数据缺失，需要手动下载")
    files = data.get("local_files", data.get("files", []))
    if files:
        details.append(f"文件：{len(files)} 个")
    error = ""
    if status == "failed":
        error = data.get("error", "数据检查失败")
    return details, error


@_reg("上传数据")
def _fmt_upload_data(data: dict) -> tuple[list[str], str]:
    details = []
    uploaded = data.get("uploaded", data.get("succeeded", 0))
    total = data.get("total", data.get("total_files", 0))
    if total:
        details.append(f"上传完成：{uploaded}/{total} 个文件")
    else:
        details.append(f"上传完成：{uploaded} 个文件")
    size = data.get("total_size", data.get("size_mb", ""))
    if size:
        details.append(f"总大小：{size}")
    error = ""
    if data.get("status") == "failed":
        error = data.get("error", "上传失败")
    return details, error


@_reg("SSH 执行")
def _fmt_ssh_execute(data: dict) -> tuple[list[str], str]:
    details = []
    ec = data.get("exit_code", -1)
    details.append(f"exit code: {ec}")
    stdout = data.get("stdout", "")
    stderr = data.get("stderr", "")
    if stdout:
        lines = stdout.count("\n")
        details.append(f"stdout：约 {lines} 行")
    if stderr:
        lines = stderr.count("\n")
        details.append(f"stderr：约 {lines} 行")
    error = ""
    if ec != 0:
        error = stderr[:200] if stderr else f"命令返回非零退出码 {ec}"
    return details, error


@_reg("读取文件")
def _fmt_read_file(data: dict) -> tuple[list[str], str]:
    details = []
    if data.get("status") == "failed":
        return [], data.get("error", "读取失败")
    content = data.get("content", "")
    if content:
        lines = len(content.split("\n"))
        details.append(f"已读取 {lines} 行")
    else:
        details.append("文件读取完毕")
    return details, ""


@_reg("检查路径")
def _fmt_inspect_path(data: dict) -> tuple[list[str], str]:
    details = []
    if data.get("status") == "failed":
        return [], data.get("error", "路径检查失败")
    kind = "目录" if data.get("is_dir") else "文件"
    details.append(f"{kind}：{data.get('path', '')}")
    if data.get("size_bytes") is not None:
        details.append(f"大小：{data.get('size_bytes')} bytes")
    return details, ""


@_reg("列出文件")
def _fmt_list_files(data: dict) -> tuple[list[str], str]:
    details = []
    if data.get("status") == "failed":
        return [], data.get("error", "列目录失败")
    details.append(
        f"{data.get('path', '')}：共 {data.get('count', 0)} 项，返回 {data.get('returned', 0)} 项"
    )
    for item in data.get("items", [])[:5]:
        marker = "目录" if item.get("kind") == "directory" else "文件"
        details.append(f"{marker}：{item.get('name', '')}")
    if data.get("truncated"):
        details.append("结果已截断")
    return details, ""


@_reg("搜索文件")
def _fmt_search_files(data: dict) -> tuple[list[str], str]:
    details = []
    if data.get("status") == "failed":
        return [], data.get("error", "搜索文件失败")
    details.append(
        f"命中 {data.get('count', 0)} 项，返回 {data.get('returned', 0)} 项"
    )
    for item in data.get("items", [])[:5]:
        details.append(item.get("path", item.get("name", "")))
    if data.get("truncated"):
        details.append("结果已截断")
    return details, ""


@_reg("搜索文本")
def _fmt_search_text(data: dict) -> tuple[list[str], str]:
    details = []
    if data.get("status") == "failed":
        return [], data.get("error", "搜索文本失败")
    details.append(f"命中 {data.get('match_count', 0)} 行")
    for item in data.get("matches", [])[:5]:
        details.append(f"{item.get('path', '')}:{item.get('line', '')}")
    if data.get("truncated"):
        details.append("结果已截断")
    return details, ""


# ── log_tool 装饰器（连续相同工具批处理） ──────────────────────────────────

def _format_tool_arguments(
    func,
    args: tuple,
    kwargs: dict,
    log_fields: tuple[str, ...],
) -> str:
    """从实际调用参数中提取允许写入日志的字段。"""
    if not log_fields:
        return ""
    try:
        bound = inspect.signature(func).bind_partial(*args, **kwargs)
    except TypeError:
        return ""
    parts = []
    for field_name in log_fields:
        if field_name not in bound.arguments:
            continue
        value = json.dumps(
            bound.arguments[field_name],
            ensure_ascii=False,
            separators=(",", ":"),
            default=str,
        )
        parts.append(f"{field_name}={value}")
    return f" {' '.join(parts)}" if parts else ""


def log_tool(
    formatter_name: str,
    *,
    log_fields: tuple[str, ...] = (),
):
    """记录每次工具调用，并按需附加经过允许的调用参数。"""
    import functools

    def decorator(func):
        tool_name = func.__name__.removeprefix("_handle_")

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            om = _output_manager
            if om is None:
                return func(*args, **kwargs)

            arguments = _format_tool_arguments(
                func,
                args,
                kwargs,
                log_fields,
            )
            om.start_tool(tool_name, arguments)
            om.start_spinner()

            try:
                result = func(*args, **kwargs)
                _append_tool_detail(
                    om,
                    tool_name,
                    formatter_name,
                    result,
                )
                om.complete_tool(tool_name)
                return result
            except Exception as e:
                om.fail_tool(tool_name, str(e))
                raise

        return wrapper
    return decorator


def _append_tool_detail(
    om: OutputManager,
    tool_name: str,
    formatter_name: str,
    result: str,
):
    """解析工具结果并追加到详情行。"""
    try:
        data = json.loads(result) if isinstance(result, str) else result
    except json.JSONDecodeError:
        if isinstance(result, str):
            lines = result.count("\n")
            if lines > 1:
                om.add_tool_detail(tool_name, f"已读取 {lines} 行")
            elif result:
                om.add_tool_detail(tool_name, result[:200])
        return

    if not isinstance(data, dict):
        om.add_tool_detail(tool_name, str(data)[:200])
        return

    formatter = _TOOL_FORMATTERS.get(formatter_name)
    if formatter:
        details, error = formatter(data)
        for d in details:
            om.add_tool_detail(tool_name, d)
        if error:
            om.add_tool_detail(tool_name, f"✗ {error}")
        return

    if data.get("status") in ("failed", "error", "rejected"):
        err = data.get("error") or data.get("message")
        if not err:
            errors = data.get("errors")
            if isinstance(errors, list) and errors:
                err = "; ".join(str(item) for item in errors[:3])
        if not err:
            err = "未知错误"
        om.add_tool_detail(tool_name, f"✗ {err}")
        return

    for key in ("summary", "message"):
        val = data.get(key)
        if val:
            om.add_tool_detail(tool_name, _safe_str(val))


# ── Spinner（模块级接口） ──────────────────────────────────────────────────


def start_spinner(msg: str = "AI 思考中..."):
    """启动 AI 等待 spinner。"""
    om = _output_manager
    if om:
        om.start_spinner(msg)


def stop_spinner(final_msg: str = ""):
    """停止 spinner。"""
    om = _output_manager
    if om:
        om.stop_spinner()


# ── 输入提示 ────────────────────────────────────────────────────────────────


def prompt(message: str = "> ") -> str:
    """显示输入提示并等待用户输入。

    prompt_toolkit 直接接管终端，不与任何 Live 竞争。
    """
    from prompt_toolkit import prompt as _ptk_prompt

    om = _output_manager
    if om:
        om.stop_spinner()  # 确保 spinner 不影响输入
    try:
        return _ptk_prompt(message, history=_prompt_history)
    except (EOFError, KeyboardInterrupt):
        raise
    except Exception:
        raise


_prompt_history = InMemoryHistory()


# ── 模块级快捷函数（全局单例） ────────────────────────────────────────────

_output_manager: OutputManager | None = None


def init_output(log_dir: str = ""):
    global _output_manager
    _output_manager = OutputManager(log_dir)
    _patch_print_for_readable_log()

    @atexit.register
    def _cleanup():
        om = _output_manager
        if om:
            om.stop_spinner()


def _get() -> OutputManager:
    assert _output_manager is not None, (
        "OutputManager 未初始化，请在 main.py 中调用 init_output()"
    )
    return _output_manager


def get_terminal_content_width() -> int:
    """返回普通日志行可使用的终端宽度，预留两个前导空格。"""
    if _output_manager is None:
        return 118
    return max(40, _output_manager._console.width - 2)


def get_readable_log_path() -> str:
    """返回当前 AgentRun 的 readable.log 路径；未绑定时返回空字符串。"""
    if _output_manager is None:
        return ""
    log_file = _output_manager._readable_log_file.get()
    return str(log_file) if log_file is not None else ""


def info(msg: str, log_msg: str | None = None):
    """输出提示信息；log_msg 仅写入 readable.log。"""
    if _output_manager is None:
        print(msg)
        return
    _output_manager.info(msg, log_msg)


def success(msg: str):
    _get().success(msg)


def warn(msg: str):
    _get().warn(msg)


def error(msg: str):
    _get().error(msg)


def tool(name: str, detail_text: str | None = None):
    _get().tool(name, detail_text)


def start_tool(name: str):
    _get().start_tool(name)


def complete_tool(name: str):
    _get().complete_tool(name)


def fail_tool(name: str, error: str):
    _get().fail_tool(name, error)


def detail(msg: str):
    _get().detail(msg)


def plan(msg: str):
    _get().plan(msg)


def step(num: int, total: int, status: str, note: str = ""):
    _get().step(num, total, status, note)


def debug(msg: str):
    _get().debug(msg)


def user_input(msg: str):
    _get().user_input(msg)


def ai_response(msg: str):
    _get().ai_response(msg)


def bind_agent_run_log(
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
    title: str = "",
):
    return _get().bind_agent_run_log(
        project_id,
        conversation_id,
        agent_run_id,
        title,
    )


def unbind_agent_run_log(token):
    _get().unbind_agent_run_log(token)


def bind_readable_log(log_file: str | Path, title: str = ""):
    """Bind readable output to a caller-provided file path."""
    return _get().bind_readable_log(log_file, title)


def unbind_readable_log(token):
    """Finish a caller-provided readable log binding."""
    _get().unbind_readable_log(token)


def show_welcome():
    _get().show_welcome()
