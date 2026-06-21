"""统一输出/日志管理器 — console.print 追加模式 + 文件日志。

不依赖 rich.Live，所有内容通过 console.print() 直接追加到终端。
工具进度使用 \r spinner（线程），不与主输出竞争。

用法：
    from agent.output import init_output, info, tool, detail, plan, step, session_start

    init_output("data/logs")
    session_start("成都区域 WRF 模拟")

    info("正在检查环境...")
    step(3, 10, "in_progress", "生成 namelist")
"""

from __future__ import annotations

import atexit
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


# ── OutputManager ───────────────────────────────────────────────────────────


class OutputManager:
    """统一输出管理器 — console.print 追加输出 + 线程 spinner。

    所有方法通过 console.print() 直接输出到终端，append-only。
    工具等待期间用独立的 \r spinner 线程动画。
    """

    def __init__(self, log_dir: str = ""):
        self._log_dir = Path(log_dir) if log_dir else Path.cwd() / "data" / "logs"
        self._log_dir.mkdir(parents=True, exist_ok=True)
        self._log_file: Path | None = None
        self._session_start_ts: float = 0.0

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
        """启动 spinner 线程（幂等：已运行则忽略）。"""
        if self._spinner_thread and self._spinner_thread.is_alive():
            return
        self._spinner_stop.clear()
        self._spinner_label = msg
        self._spinner_thread = threading.Thread(target=self._spinner_loop, daemon=True)
        self._spinner_thread.start()

    def stop_spinner(self):
        """停止 spinner 线程并清除行。"""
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
        if self._log_file:
            try:
                with open(self._log_file, "a", encoding="utf-8") as f:
                    f.write(msg + "\n")
            except OSError:
                pass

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

    def info(self, msg: str):
        self._prep_output()
        self._console.print(Text(f"  {msg}"))
        self._write_log(f"  {_ts()} [INFO] {msg}")

    def success(self, msg: str):
        self._prep_output()
        self._console.print(Text(f"  {msg}", style="green"))
        self._write_log(f"  {_ts()} [OK] {msg}")

    def warn(self, msg: str):
        self._prep_output()
        self._console.print(Text(f"  {msg}", style="yellow"))
        self._write_log(f"  {_ts()} [WARN] {msg}")

    def error(self, msg: str):
        self._prep_output()
        self._console.print(Text(f"  {msg}", style="red"))
        self._write_log(f"  {_ts()} [ERROR] {msg}")

    def user_input(self, msg: str):
        """记录用户输入并回显到终端。"""
        self._prep_output()
        self._console.print(Text(f">  {msg}", style="bold bright_white"))
        self._write_log(f"  {_ts()} [用户] {msg}")

    def ai_response(self, msg: str):
        self._prep_output()
        try:
            self._console.print(Markdown(msg))
        except Exception:
            self._console.print(Text(f"\n{msg}\n"))
        self._write_log(f"\n[AI] {msg}\n")

    def plan(self, msg: str):
        self._prep_output()
        self._console.print(Text(f"    {msg}", style="blue"))
        self._write_log(f"  {_ts()} [规划] {msg}")

    def tool(self, name: str, detail_text: str | None = None):
        """简单的工具日志（不通过 log_tool 装饰器时的备选）。"""
        self._prep_output()
        self._console.print(Text(f"  [工具: {name}]", style="cyan"))
        self._write_log(f"  {_ts()} [工具] {name}")
        if detail_text:
            self._write_log(f"  {_ts()} [DETAIL] {detail_text}")

    def detail(self, msg: str):
        """只写日志，不输出到终端。"""
        self._write_log(f"  {_ts()} [DETAIL] {msg}")

    def debug(self, msg: str):
        """只写日志，不输出到终端。"""
        self._write_log(f"  {_ts()} [DEBUG] {msg}")

    # ── 工具批处理（被 log_tool 装饰器调用） ────────────────────────────

    def start_tool(self, name: str):
        """启动一个新工具批。"""
        self._prep_output()
        t = ToolNode(name=name, status="running", start_time=time.time())
        self._batch_tool = t
        self._console.print(Text(f"    ⏳ {name}", style="cyan"))
        self._write_log(f"  {_ts()} [工具开始] {name}")

    def add_tool_detail(self, name: str, detail_text: str):
        """向当前工具追加详情行。"""
        if self._batch_tool and self._batch_tool.name == name:
            self._prep_output()
            self._batch_tool.details.append(detail_text)
            self._console.print(Text(f"      {detail_text}", style="bright_black"))
            self._write_log(f"  {_ts()} [工具详情] {name}: {detail_text}")

    def complete_tool(self, name: str):
        """完成当前工具批。"""
        if self._batch_tool and self._batch_tool.name == name:
            self._prep_output()
            self._batch_tool.status = "completed"
            self._batch_tool.elapsed = time.time() - self._batch_tool.start_time
            if self._steps and self._steps[-1].status == "in_progress":
                self._steps[-1].tools.append(self._batch_tool)
            self._console.print(Text(f"    ● {name} ✓ ({self._batch_tool.elapsed:.1f}s)", style="green"))
            self._batch_tool = None
            self._write_log(f"  {_ts()} [工具完成] {name}")

    def fail_tool(self, name: str, error: str):
        """标记当前工具批为失败。"""
        if self._batch_tool and self._batch_tool.name == name:
            self._prep_output()
            self._batch_tool.status = "failed"
            self._batch_tool.error = error
            if self._steps and self._steps[-1].status == "in_progress":
                self._steps[-1].tools.append(self._batch_tool)
            self._console.print(Text(f"    ✘ {name}: {error}", style="red"))
            self._batch_tool = None
            self._write_log(f"  {_ts()} [工具失败] {name}: {error}")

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
        self._console.print(Text(f"  {icon} {num}/{total}  {note}", style=style))
        self._write_log(f"  {_ts()} [步骤] {num}/{total} {status}{' — ' + note if note else ''}")

    # ── 对话生命周期 ─────────────────────────────────────────────────────

    def session_start(self, desc: str):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe = "".join(c for c in desc[:30] if c.isalnum() or c in " _-").strip()
        self._log_file = self._log_dir / f"{ts}_{safe[:20]}.log"
        self._session_start_ts = time.time()

        sep = "=" * 66
        self._write_log(
            f"{sep}\n"
            f"  WPAgent 会话开始  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"  用户输入: {desc}\n"
            f"{sep}\n"
        )

    def session_end(self):
        if self._session_start_ts:
            elapsed = time.time() - self._session_start_ts
            self._write_log(f"\n══ 会话结束 ({elapsed:.0f}s) ══\n")
            self._session_start_ts = 0.0
            self._log_file = None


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
    cfg = data.get("config_dir", "")
    if cfg:
        details.append(f"配置文件：{cfg}")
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
    errors = data.get("errors", [])
    warnings = data.get("warnings", [])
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
        icon = "✓" if pstatus in ("ok", "done") else "✗"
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


@_reg("下载 Trial")
def _fmt_download_trial(data: dict) -> tuple[list[str], str]:
    details = []
    if data.get("status") == "ok":
        details.append(f"下载完成：{data.get('downloaded', 0)}/{data.get('total_remote', 0)} 个文件")
        trial_dir = data.get("trial_dir", "")
        if trial_dir:
            details.append(f"路径：{trial_dir}")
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
    details = []
    domains = data.get("domains", {})
    if domains:
        for dkey, dval in domains.items():
            dims = dval.get("dimensions", {})
            surface = dval.get("surface", {})
            t2 = surface.get("T2", {})
            wspd = surface.get("WSPD10", {}) or surface.get("wind_speed", {})
            psfc = surface.get("PSFC", {})
            line = f"{dkey}（{dims.get('west_east', '?')}×{dims.get('south_north', '?')} 网格）"
            details.append(line)
            if t2:
                tmin = t2.get("min", "")
                tmax = t2.get("max", "")
                tmean = t2.get("mean", "")
                details.append(f"  T2：{tmin} ~ {tmax}（均值 {tmean}）")
            if wspd:
                details.append(f"  风速：{wspd.get('min', '?')} ~ {wspd.get('max', '?')} m/s")
            if psfc:
                details.append(f"  气压：{psfc.get('min', '?')} ~ {psfc.get('max', '?')} hPa")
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
    from agent.tools.plot_prompts import PLOT_INDEX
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
        details.append(f"{len(changes)} 项修改已应用" if data.get("status") == "applied" else f"{len(changes)} 项修改被拒绝")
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
    error = ""
    if data.get("status") in ("rejected",):
        error = "修改被拒绝"
    return details, error


@_reg("检查 wrfout")
def _fmt_inspect_wrfout(data: dict) -> tuple[list[str], str]:
    details = []
    details.append(f"文件：{data.get('file', '?')}（{data.get('size_readable', '?')}）")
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


@_reg("列出 Trial")
def _fmt_list_trials(data: dict) -> tuple[list[str], str]:
    details = []
    trials = data.get("trials", [])
    if not trials:
        details.append("无 trial 目录")
        return details, ""
    details.append(f"共 {len(trials)} 个 Trial")
    for t in trials:
        name = t.get("name", "")
        nfiles = t.get("files", 0)
        size = t.get("size", "")
        wrfout = t.get("wrfout_files", 0)
        details.append(f"  {name}：{nfiles} 文件，{size}，{wrfout} wrfout")
    return details, ""


@_reg("清理 Trial")
def _fmt_cleanup_trials(data: dict) -> tuple[list[str], str]:
    details = []
    if data.get("dry_run"):
        details.append(f"模拟运行：可删除 {data.get('to_delete', 0)} 个 trial")
    else:
        details.append(f"已删除 {data.get('to_delete', 0)} 个 trial")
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


@_reg("分解任务")
def _fmt_decompose_task(data: dict) -> tuple[list[str], str]:
    details = []
    steps = data.get("steps", [])
    total = data.get("total_steps", len(steps))
    details.append(f"计划已创建，共 {total} 步")
    for s in steps:
        num = s.get("step", 0)
        name = s.get("name", "")
        desc = s.get("description", "")
        details.append(f"  {num}. {name} — {desc}")
    return details, ""


@_reg("回顾计划")
def _fmt_reflect(data: dict) -> tuple[list[str], str]:
    details = []
    stats = data.get("stats", {})
    total = stats.get("total", 0)
    completed = stats.get("completed", 0)
    failed = stats.get("failed", 0)
    skipped = stats.get("skipped", 0)
    details.append(f"计划完成：{completed}/{total} 步成功，{failed} 步失败，{skipped} 步跳过")
    for fs in data.get("failed_steps", []):
        details.append(f"  ✗ 步骤{fs.get('step')}「{fs.get('name')}」: {fs.get('note', '未记录原因')}")
    advice = data.get("advice", "")
    if advice:
        details.append(advice)
    error = ""
    if failed > 0:
        error = f"{failed} 步失败"
    return details, error


# ── log_tool 装饰器（连续相同工具批处理） ──────────────────────────────────

_lt_batch_name = ""
_lt_om_ref: OutputManager | None = None


def log_tool(display_name: str):
    """工具函数装饰器：自动管理工具批处理的起止和详情显示。

    连续相同名称的工具自动归入同一批，只显示一个工具图标。
    """
    import functools
    import json

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            global _lt_batch_name, _lt_om_ref
            om = _output_manager
            if om is None:
                return func(*args, **kwargs)
            _lt_om_ref = om

            # 不同工具：关闭前一批
            if _lt_batch_name and _lt_batch_name != display_name:
                om.complete_tool(_lt_batch_name)
                _lt_batch_name = ""

            # 新工具：启动批
            if _lt_batch_name != display_name:
                om.start_tool(display_name)
                om.start_spinner()  # 工具执行期间 spinner 动画
                _lt_batch_name = display_name

            try:
                result = func(*args, **kwargs)
                _append_tool_detail(om, display_name, result)
                return result
            except Exception as e:
                om.fail_tool(display_name, str(e))
                _lt_batch_name = ""
                raise

        return wrapper
    return decorator


def _append_tool_detail(om: OutputManager, name: str, result: str):
    """解析工具结果并追加到详情行。"""
    import json
    try:
        data = json.loads(result) if isinstance(result, str) else result
    except json.JSONDecodeError:
        if isinstance(result, str):
            lines = result.count("\n")
            if lines > 1:
                om.add_tool_detail(name, f"已读取 {lines} 行")
            elif result:
                om.add_tool_detail(name, result[:200])
        return

    if not isinstance(data, dict):
        om.add_tool_detail(name, str(data)[:200])
        return

    if data.get("status") in ("failed", "error", "rejected"):
        err = data.get("error", data.get("message", "未知错误"))
        om.add_tool_detail(name, f"✗ {err}")
        return

    formatter = _TOOL_FORMATTERS.get(name)
    if formatter:
        details, error = formatter(data)
        for d in details:
            om.add_tool_detail(name, d)
        if error:
            om.add_tool_detail(name, f"✗ {error}")
        return

    for key in ("summary", "message"):
        val = data.get(key)
        if val:
            om.add_tool_detail(name, _safe_str(val))


def flush_tool_batch():
    """刷新待处理的工具批处理。"""
    global _lt_batch_name, _lt_om_ref
    if _lt_batch_name and _lt_om_ref:
        _lt_om_ref.complete_tool(_lt_batch_name)
        _lt_batch_name = ""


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


def info(msg: str):
    _get().info(msg)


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


def show_welcome():
    _get().show_welcome()


def session_start(desc: str):
    _get().session_start(desc)


def session_end():
    _get().session_end()
