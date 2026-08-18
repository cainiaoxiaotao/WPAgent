"""本地文件控制工具。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from agno.tools import tool
from agent.output import log_tool
from app.common.artifact import _filesystem_path

_V4_ROOT = Path(__file__).resolve().parents[3]
_TEXT_ENCODINGS = ("utf-8-sig", "utf-8", "gbk", "gb18030")
_SKIP_TEXT_SUFFIXES = {
    ".bin", ".exe", ".dll", ".so", ".pyd", ".zip", ".gz", ".tar", ".7z", ".rar",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".pdf", ".nc",
    ".grb", ".grib", ".grib2",
}
_AGENT_SOURCE_DIRS = (
    _V4_ROOT / "agent" / "tools",
    _V4_ROOT / "agent" / "runtime_core",
    _V4_ROOT / "agent" / "runtime.py",
)
_STABLE_EXECUTION_SCRIPTS = {
    (
        _V4_ROOT
        / "skills"
        / "simulation-optimization"
        / "scripts"
        / name
    ).resolve()
    for name in (
        "validate_contract.py",
        "candidate_comparison.py",
        "validate_optimization_bundle.py",
    )
}


def _json(data: dict[str, Any]) -> str:
    """统一返回 JSON 字符串，避免中文被转义。"""
    return json.dumps(data, ensure_ascii=False)


def _display_path(path: Path) -> str:
    """把绝对路径转换成优先相对 V4 根目录的展示路径。"""
    try:
        # 用 abspath 而不是 resolve()：data 目录是指向 E 盘的 junction，
        # resolve() 会穿透到真实物理盘，导致无法相对 V4 根计算。
        return Path(os.path.abspath(path)).relative_to(
            Path(os.path.abspath(_V4_ROOT))
        ).as_posix()
    except ValueError:
        return str(path)


def _plain_path(path: Path) -> Path:
    """去掉 \\\\?\\ 长路径前缀，还原普通路径（仅用于展示/返回）。"""
    text = str(path)
    if text.startswith("\\\\?\\UNC\\"):
        return Path("\\\\" + text[len("\\\\?\\UNC\\"):])
    if text.startswith("\\\\?\\"):
        return Path(text[4:])
    return path


def _resolve_path(path: str) -> Path:
    """解析绝对或相对路径，并限制在 V4 根目录内。

    注意：不能用 Path.resolve()。V4/data 是指向 E 盘的 junction，
    resolve() 会把它穿透成真实物理路径（如 E:\\wpagent_data\\...），
    导致 relative_to(V4 根) 校验失败。os.path.abspath 只做规范化、
    保留 junction 逻辑路径，文件系统操作仍会自动跟随 junction。
    """
    raw = Path(path).expanduser()
    if raw.is_absolute():
        target = Path(os.path.abspath(raw))
    else:
        target = Path(os.path.abspath(_V4_ROOT / raw))
    try:
        target.relative_to(Path(os.path.abspath(_V4_ROOT)))
    except ValueError:
        raise ValueError("不允许访问 V4 目录之外的路径")
    return target


def _is_agent_source_path(path: Path) -> bool:
    """判断路径是否指向 Agent 自身实现源码。"""
    resolved = path.resolve()
    return any(
        resolved == source.resolve() or source.resolve() in resolved.parents
        for source in _AGENT_SOURCE_DIRS
    )


def _is_stable_execution_script(path: Path) -> bool:
    """Return whether a script must be copied and executed, not prompted."""
    return path.resolve() in _STABLE_EXECUTION_SCRIPTS


def _read_text_with_fallback(target: Path) -> tuple[str, str]:
    """按常见编码依次读取文本文件。"""
    last_error: Exception | None = None
    for encoding in _TEXT_ENCODINGS:
        try:
            return target.read_text(encoding=encoding), encoding
        except UnicodeDecodeError as exc:
            last_error = exc
    raise UnicodeDecodeError(
        "unknown",
        b"",
        0,
        1,
        f"无法用这些编码读取文件: {', '.join(_TEXT_ENCODINGS)}; {last_error}",
    )


def _file_info(path: Path) -> dict[str, Any]:
    """提取文件或目录的基础信息。"""
    fs = _filesystem_path(path)
    plain = _plain_path(path)
    stat = fs.stat()
    return {
        "name": plain.name,
        "path": _display_path(plain),
        "absolute_path": str(plain),
        "kind": "directory" if fs.is_dir() else "file",
        "size_bytes": stat.st_size,
        "suffix": plain.suffix,
        "modified_at": stat.st_mtime,
    }


def _limited_items(items: list[dict[str, Any]], limit: int) -> tuple[list[dict[str, Any]], bool]:
    """按 limit 截断列表，并返回是否发生截断。"""
    if limit <= 0:
        limit = 100
    return items[:limit], len(items) > limit


def _nearest_existing_dir(target: Path) -> Path | None:
    """向上查找最近存在的祖先目录；target 本身不存在时返回其父级中最接近的已有目录。"""
    current = Path(os.path.abspath(target))
    while not _filesystem_path(current).exists():
        parent = current.parent
        if parent == current:
            return None
        current = parent
    return current


def _suggest_nearby(target: Path, limit: int = 20) -> list[dict[str, str]]:
    """返回最近存在的祖先目录下的一级子项（名称与类型），供 Agent 重新定位真实路径。

    系统演进过程中目录/文件可能被移动或删除，Agent 记忆中的固定路径可能过时。
    """
    nearest = _nearest_existing_dir(target)
    if nearest is None:
        return []
    try:
        children = sorted(
            _filesystem_path(nearest).iterdir(),
            key=lambda p: (not _filesystem_path(p).is_dir(), _plain_path(p).name.lower()),
        )
    except OSError:
        return []
    items: list[dict[str, str]] = []
    for child in children:
        if len(items) >= limit:
            break
        try:
            is_dir = _filesystem_path(child).is_dir()
        except OSError:
            is_dir = False
        items.append({
            "name": _plain_path(child).name,
            "kind": "directory" if is_dir else "file",
        })
    return items


def _path_not_found(target: Path, noun: str) -> dict[str, Any]:
    """路径不存在时的失败响应：附加上最近已有祖先目录及其一级子项，帮助定位真实路径。

    返回候选目录而非裸报错，引导 Agent 按真实目录名重新定位，而不是用假设路径原地重试。
    """
    error = f"{noun}不存在: {target}"
    nearest = _nearest_existing_dir(target)
    if nearest is not None:
        error += f"。最近存在的目录: {_display_path(nearest) or '.'}"
    return {
        "status": "failed",
        "error": error,
        "nearby": _suggest_nearby(target),
        "hint": "路径可能因系统版本演进而移动或删除；请根据 nearby 中的真实目录名重新定位，不要用假设路径原地重试。",
    }


@tool(name="inspect_path", show_result=True)
@log_tool("检查路径", log_fields=("path",))
def _handle_inspect_path(path: str) -> str:
    """检查 V4 项目目录下的路径是否存在，以及它是文件还是目录。

    Args:
        path: 文件或目录路径。支持相对于 V4 根目录的路径，也支持 V4 内部绝对路径。
    """
    try:
        target = _resolve_path(path)
        fs_target = _filesystem_path(target)
        if not fs_target.exists():
            return _json({
                "status": "failed",
                "exists": False,
                "path": path,
                **_path_not_found(target, "路径"),
            })
        data = _file_info(target)
        data.update({
            "status": "succeeded",
            "exists": True,
            "is_file": fs_target.is_file(),
            "is_dir": fs_target.is_dir(),
        })
        return _json(data)
    except Exception as e:
        return _json({"status": "failed", "error": str(e)})


@tool(name="list_files", show_result=True)
@log_tool("列出文件", log_fields=("path", "pattern"))
def _handle_list_files(
    path: str,
    pattern: str = "*",
    recursive: bool = False,
    max_items: int = 100,
) -> str:
    """列出 V4 项目目录下某个目录中的文件和子目录。

    Args:
        path: 目录路径。支持相对于 V4 根目录的路径，也支持 V4 内部绝对路径。
        pattern: 文件名匹配模式，如 "*.csv"、"RADAR*.csv"，默认 "*"。
        recursive: 是否递归列出子目录，默认 False。
        max_items: 最多返回多少条，默认 100。
    """
    try:
        target = _resolve_path(path)
        fs_target = _filesystem_path(target)
        if not fs_target.exists():
            return _json(_path_not_found(target, "目录"))
        if not fs_target.is_dir():
            return _json({"status": "failed", "error": f"路径不是目录: {target}"})

        iterator = fs_target.rglob(pattern) if recursive else fs_target.glob(pattern)
        items = sorted(
            (_file_info(item) for item in iterator),
            key=lambda item: (item["kind"] != "directory", item["name"].lower()),
        )
        limited, truncated = _limited_items(items, max_items)
        return _json({
            "status": "succeeded",
            "path": _display_path(target),
            "absolute_path": str(target),
            "pattern": pattern,
            "recursive": recursive,
            "count": len(items),
            "returned": len(limited),
            "truncated": truncated,
            "items": limited,
        })
    except Exception as e:
        return _json({"status": "failed", "error": str(e)})


@tool(name="search_files", show_result=True)
@log_tool("搜索文件", log_fields=("root", "query"))
def _handle_search_files(
    root: str,
    query: str,
    max_items: int = 100,
) -> str:
    """按文件名关键词搜索 V4 项目目录下的文件和目录。

    Args:
        root: 搜索根目录。支持相对于 V4 根目录的路径，也支持 V4 内部绝对路径。
        query: 文件名关键词，不区分大小写，例如 "radar"、"20260522"、".csv"。
        max_items: 最多返回多少条，默认 100。
    """
    try:
        target = _resolve_path(root)
        fs_target = _filesystem_path(target)
        if not fs_target.exists():
            return _json(_path_not_found(target, "搜索根目录"))
        if not fs_target.is_dir():
            return _json({"status": "failed", "error": f"搜索根路径不是目录: {target}"})
        needle = query.lower()
        items = sorted(
            (
                _file_info(item)
                for item in fs_target.rglob("*")
                if needle in item.name.lower()
            ),
            key=lambda item: item["path"].lower(),
        )
        limited, truncated = _limited_items(items, max_items)
        return _json({
            "status": "succeeded",
            "root": _display_path(target),
            "query": query,
            "count": len(items),
            "returned": len(limited),
            "truncated": truncated,
            "items": limited,
        })
    except Exception as e:
        return _json({"status": "failed", "error": str(e)})


@tool(name="search_text", show_result=True)
@log_tool(
    "搜索文本",
    log_fields=("root", "query", "file_pattern"),
)
def _handle_search_text(
    root: str,
    query: str,
    file_pattern: str = "*",
    max_matches: int = 50,
    max_file_size_mb: int = 10,
) -> str:
    """在 V4 项目目录下搜索文本内容。

    Args:
        root: 搜索根目录或单个文件路径。
        query: 要搜索的单个普通文本关键词，不区分大小写。按字面匹配，
            不支持正则表达式或用竖线连接多个关键词；多个关键词应分别调用。
        file_pattern: 文件名匹配模式，如 "*.csv"、"*.log"，默认 "*"。
        max_matches: 最多返回多少条匹配，默认 50。
        max_file_size_mb: 跳过超过该大小的文件，默认 10 MB。
    """
    try:
        target = _resolve_path(root)
        if _is_agent_source_path(target):
            return _json({
                "status": "skipped",
                "reason": (
                    "运行数值模拟任务时不搜索 Agent 自身工具源码；"
                    "请按已加载 Skill 和标准工具结果继续。"
                ),
                "root": _display_path(target),
                "query": query,
            })
        fs_target = _filesystem_path(target)
        if not fs_target.exists():
            return _json(_path_not_found(target, "搜索路径"))
        files = [fs_target] if fs_target.is_file() else list(fs_target.rglob(file_pattern))
        max_bytes = max(max_file_size_mb, 1) * 1024 * 1024
        needle = query.lower()
        matches: list[dict[str, Any]] = []
        skipped: list[dict[str, str]] = []

        for file_path in files:
            if len(matches) >= max_matches:
                break
            if not file_path.is_file():
                continue
            if file_path.suffix.lower() in _SKIP_TEXT_SUFFIXES:
                continue
            if file_path.stat().st_size > max_bytes:
                skipped.append({"path": _display_path(_plain_path(file_path)), "reason": "file_too_large"})
                continue
            try:
                content, encoding = _read_text_with_fallback(file_path)
            except UnicodeDecodeError:
                skipped.append({"path": _display_path(_plain_path(file_path)), "reason": "decode_failed"})
                continue
            for line_no, line in enumerate(content.splitlines(), start=1):
                if needle in line.lower():
                    matches.append({
                        "path": _display_path(_plain_path(file_path)),
                        "line": line_no,
                        "encoding": encoding,
                        "text": line[:500],
                    })
                    if len(matches) >= max_matches:
                        break

        return _json({
            "status": "succeeded",
            "root": _display_path(target),
            "query": query,
            "file_pattern": file_pattern,
            "matches": matches,
            "match_count": len(matches),
            "truncated": len(matches) >= max_matches,
            "skipped": skipped[:20],
        })
    except Exception as e:
        return _json({"status": "failed", "error": str(e)})


@tool(name="read_file", show_result=True)
@log_tool("读取文件", log_fields=("path",))
def _handle_read_file(
    path: str,
    max_lines: int | None = None,
    offset: int = 0,
) -> str:
    """读取项目目录下的本地文本文件。用于查看 Skill、配置、源码和日志等内容。

    调用前先判断任务是否确实需要文件全文：
    - SKILL.md、配置文件和普通源代码在需要理解完整语义时，可以读取全文。
    - 大型日志、CSV、观测资料和模拟输出不得默认读取全文；先通过 list_files
      查看文件大小，再使用 max_lines 读取足够完成判断的样本。
    - 只有任务明确依赖全部内容，并且文件大小适合当前上下文时，才读取全文。
    - 文件可能很大时，优先使用 search_files 定位相关内容，或调用对应的数据分析工具，
      避免把与当前任务无关的原始数据放入 LLM 上下文。

    Args:
        path: 文件路径，相对于 V4 根目录（如 "configs/chengdu_1km/namelist.wps"）
        max_lines: 可选，限制本次返回的行数；读取大型文件样本时应设置此参数
        offset: 可选，从第几行开始读取，0 表示第一行；可与 max_lines 组合分页查看
    """
    try:
        target = _resolve_path(path)
        fs_target = _filesystem_path(target)
        if not fs_target.exists():
            return _json(_path_not_found(target, "文件"))
        if fs_target.is_dir():
            return _json({
                "status": "failed",
                "error": f"路径是目录，不是文件: {target}",
                "suggestion": "请先调用 list_files 查看目录内容，再读取具体文件。",
            })
        if not fs_target.is_file():
            return _json({"status": "failed", "error": f"路径不是文件: {target}"})
        if _is_stable_execution_script(target):
            return _json({
                "status": "skipped",
                "reason": (
                    "该文件是 simulation-optimization 稳定执行脚本，"
                    "不得把正文加载到 LLM 上下文。请原样复制到 Runtime "
                    "提供的 optimization_workdir 后直接调用其公开接口。"
                ),
                "path": _display_path(target),
                "allowed_actions": ["copy", "execute"],
            })

        content, encoding = _read_text_with_fallback(fs_target)

        if offset < 0:
            return _json({"status": "failed", "error": "offset 不能小于 0"})
        if offset or (max_lines is not None and max_lines > 0):
            lines = content.splitlines()
            end = offset + max_lines if max_lines is not None and max_lines > 0 else None
            selected = lines[offset:end]
            content = "\n".join(selected)
            if end is not None and end < len(lines):
                content += (
                    f"\n\n... (已截断，共 {len(lines)} 行，"
                    f"当前显示第 {offset + 1}-{min(end, len(lines))} 行)"
                )

        return content
    except Exception as e:
        return _json({"status": "failed", "error": str(e)})


@tool(name="edit_source_file", show_result=True)
@log_tool("编辑代码文件", log_fields=("path",))
def _handle_edit_source_file(path: str, old_string: str, new_string: str) -> str:
    """编辑项目中的 .py 源代码文件。用 old_string → new_string 做原子替换。

    受 allow_code_edit 配置开关控制（config/user_config.yaml → ai.allow_code_edit）。
    正式环境默认关闭，开启需显式设置 allow_code_edit: true。

    Args:
        path: 文件路径，相对于 V4 根目录（如 "app/functions/provider_wrf.py"）
        old_string: 要被替换的原文（必须精确匹配，唯一）
        new_string: 替换后的新内容
    """
    try:
        # 1. 检查配置开关
        cfg_path = _V4_ROOT / "config" / "user_config.yaml"
        if not cfg_path.exists():
            return _json({"status": "failed", "error": "配置文件不存在"})
        import yaml
        raw_cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        allowed = raw_cfg.get("ai", {}).get("allow_code_edit", False)
        if not allowed:
            return _json({
                "status": "failed",
                "error": "代码编辑功能已禁用。管理员需在 config/user_config.yaml 中设置 ai.allow_code_edit: true 以开启。",
            })

        # 2. 路径安全校验
        target = _resolve_path(path)
        fs_target = _filesystem_path(target)
        if target.suffix != ".py":
            return _json({"status": "failed", "error": f"只允许编辑 .py 文件: {target.suffix}"})
        if not fs_target.exists():
            return _json({"status": "failed", "error": f"文件不存在: {target}"})
        if not fs_target.is_file():
            return _json({"status": "failed", "error": f"路径不是文件: {target}"})

        # 3. 读取当前内容
        content = fs_target.read_text(encoding="utf-8")

        # 4. 检查 old_string 出现次数
        count = content.count(old_string)
        if count == 0:
            return _json({"status": "failed", "error": "未找到匹配的 old_string"})
        if count > 1:
            return _json({
                "status": "failed",
                "error": f"old_string 匹配到 {count} 处，不是唯一匹配。请提供更多上下文",
            })

        # 5. 执行替换
        new_content = content.replace(old_string, new_string, 1)
        fs_target.write_text(new_content, encoding="utf-8")

        return _json({
            "status": "succeeded",
            "path": str(target),
        })

    except Exception as e:
        return _json({"status": "failed", "error": str(e)})


FILE_CONTROL_TOOLS = [
    _handle_inspect_path,
    _handle_list_files,
    _handle_search_files,
    _handle_search_text,
    _handle_read_file,
    _handle_edit_source_file,
]
