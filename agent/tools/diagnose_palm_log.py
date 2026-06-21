"""PALM 日志诊断工具 — 解析 RUN_CONTROL / palm_stdout.log，自动识别崩溃原因。

对标 WRF 的 diagnose_rsl_log，但针对 PALM 的日志输出格式。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from agno.tools import tool
from agent.output import log_tool

_V4_ROOT = Path(__file__).resolve().parent.parent.parent

# ── PALM 崩溃签名 ──────────────────────────────────────────────────────────

PALM_SIGNATURES = [
    (
        "湍流崩溃",
        ["turbulence", "unstable", "diverging", "blow", "blowup", "unphysical"],
        "湍流计算发散。建议：减小 dt（当前值的 0.5~0.7 倍），或增大摩擦项/亚格子尺度",
    ),
    (
        "CFL 不稳定",
        ["CFL", "Courant", "dt", "cfl", "courant"],
        "时间步长过大导致 CFL 不满足。建议：将 dt 减小到当前值的 1/2",
    ),
    (
        "NaN/无穷值",
        ["NaN", "nan", "Infinity", "infinity", "floating point", "overflow", "Inf "],
        "出现了 NaN 或无穷值，可能是初始条件异常或数值发散。建议：检查初始场和 dt",
    ),
    (
        "MPI 异常终止",
        ["MPI_ABORT", "mpi_abort", "MPI_ERR", "rank", "comm", "abort"],
        "MPI 通信异常。建议：检查 MPI 进程数是否匹配核心数，重试时减少进程数",
    ),
    (
        "文件 I/O 错误",
        ["NetCDF", "netcdf", "HDF5", "hdf5", "file", "cannot open", "permission denied",
         "No such file", "write error", "Disk quota"],
        "文件读写错误。建议：检查磁盘空间、文件权限和 NetCDF 库版本",
    ),
    (
        "嵌套边界问题",
        ["nesting", "boundary", "parent", "nest", "interpolation"],
        "嵌套边界处理出错。建议：检查嵌套配置参数（px, py, 各域网格比例）",
    ),
    (
        "内存不足",
        ["allocate", "memory", "OOM", "alloc", "out of memory", "Cannot allocate"],
        "内存分配失败。建议：减少网格规模或进程数，检查 ulimit 设置",
    ),
    (
        "垂向网格问题",
        ["dz", "stretch", "vertical", "dz_stretch", "level"],
        "垂向网格拉伸参数异常。建议：检查 dz_stretch_factor/dz_stretch_level 设置",
    ),
    (
        "初始条件问题",
        ["init", "static", "topography", "terrain", "land use", "landuse",
         "INIT", "READ", "missing"],
        "初始化/静态数据读取出错。建议：检查 PALMPY/INIFOR 输出的静态文件",
    ),
    (
        "IO 块 / 并行问题",
        ["io_block", "I/O", "ior", "parallel", "pe", "processor"],
        "并行 I/O 配置异常。建议：检查 PALM 的并行设置参数",
    ),
    (
        "用户自定义代码错误",
        ["user", "module", "subroutine", "function", "undefined",
         "not found", "user_module"],
        "用户自定义模块出错。建议：检查 LES 编译时的 user_code 配置",
    ),
]

DIAGNOSE_PALM_LOG_SCHEMA = {
    "type": "object",
    "properties": {
        "trial_dir": {
            "type": "string",
            "description": "PALM trial 目录路径（远程或本地）",
        },
        "remote": {
            "type": "boolean",
            "description": "是否为远程路径，默认 True",
        },
        "log_names": {
            "type": "array",
            "items": {"type": "string"},
            "description": "要诊断的日志文件名列表，默认 [\"RUN_CONTROL\", \"palm_stdout.log\"]",
        },
    },
    "required": ["trial_dir"],
}


@tool(name="diagnose_palm_log", show_result=True)
@log_tool("诊断 PALM 日志")
def _handle_diagnose_palm_log(
    trial_dir: str,
    remote: bool = True,
    log_names: list[str] | None = None,
) -> str:
    """解析 PALM 的 RUN_CONTROL 和 palm_stdout.log，自动识别崩溃原因并给出修复建议。

    PALM 日志签名覆盖：湍流崩溃、CFL 不稳定、NaN/无穷值、MPI 异常终止、
    文件 I/O 错误、嵌套边界问题、内存不足、垂向网格问题、初始条件问题等。
    """
    if log_names is None:
        log_names = ["RUN_CONTROL", "palm_stdout.log"]

    combined_content = ""
    loaded_files = []

    if remote:
        combined_content, loaded_files = _read_remote_logs(trial_dir, log_names)
    else:
        combined_content, loaded_files = _read_local_logs(trial_dir, log_names)

    if not combined_content.strip():
        return json.dumps({
            "status": "ok",
            "files_loaded": loaded_files,
            "findings": [],
            "summary": "PALM 日志为空或不存在，模拟可能尚未启动",
        }, ensure_ascii=False)

    findings = []
    for sig_name, keywords, suggestion in PALM_SIGNATURES:
        matches = []
        for kw in keywords:
            for i, line in enumerate(combined_content.split("\n"), 1):
                if kw.lower() in line.lower():
                    matches.append(f"L{i}: {line.strip()[:200]}")
                    if len(matches) >= 3:
                        break
            if matches:
                break
        if matches:
            findings.append({
                "signature": sig_name,
                "matched_keywords": [kw for kw in keywords if kw.lower() in combined_content.lower()],
                "evidence": matches[:3],
                "suggestion": suggestion,
            })

    all_lines = combined_content.split("\n")
    tail_lines = all_lines[-30:] if len(all_lines) > 30 else all_lines

    # CFL 统计
    cfl_lines = [l for l in all_lines if "cfl" in l.lower() or "courant" in l.lower()]

    result = {
        "status": "ok",
        "files_loaded": loaded_files,
        "total_lines": len(all_lines),
        "cfl_count": len(cfl_lines),
        "findings": findings,
        "tail_30": "\n".join(tail_lines),
        "summary": _palm_diagnosis_summary(findings, len(cfl_lines)),
    }

    # 附加 error_analyzer 的修复建议
    try:
        from app.functions.error_analyzer import enhance_palm_diagnosis
        result = enhance_palm_diagnosis(result)
    except ImportError:
        pass

    return json.dumps(result, ensure_ascii=False, indent=2)


# ── 读取日志 ───────────────────────────────────────────────────────────────


def _read_remote_logs(trial_dir: str, log_names: list[str]) -> tuple[str, list[str]]:
    """远程读取 PALM 日志文件"""
    from app.services.ssh_skill_client import get_shared_client

    combined = ""
    loaded = []
    try:
        exe, _ = _palm_ssh_connect()
        for name in log_names:
            ec, out, _ = exe.execute(
                f"cat {trial_dir}/{name} 2>/dev/null || echo 'FILE_NOT_FOUND'"
            )
            if out.strip() and "FILE_NOT_FOUND" not in out:
                combined += f"\n\n### {name} ###\n" + out
                loaded.append(name)
    except Exception:
        pass
    return combined, loaded


def _read_local_logs(trial_dir: str, log_names: list[str]) -> tuple[str, list[str]]:
    """本地读取 PALM 日志文件"""
    combined = ""
    loaded = []
    td = Path(trial_dir)
    for name in log_names:
        p = td / name
        if p.exists():
            combined += f"\n\n### {name} ###\n" + p.read_text(encoding="utf-8", errors="replace")
            loaded.append(name)
    return combined, loaded


def _palm_ssh_connect():
    """建立 SSH 连接（与 palm_tools.py 一致）。"""
    from app.services.ssh_skill_client import get_shared_client
    import yaml

    cfg_path = _V4_ROOT / "config" / "user_config.yaml"
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    server_cfg = raw.get("server", {})
    palm_cfg = raw.get("palm", {},)
    palm_run_dir = palm_cfg.get("run_dir", server_cfg.get("palm_run_dir", "/home/zuofengtao/PALM"))

    exe = get_shared_client("wrf-server")
    env = {
        "palm_home": palm_cfg.get("home", server_cfg.get("palm_home", "/home/zuofengtao/PALM")),
        "palm_run_dir": palm_run_dir,
    }
    return exe, env


def _palm_diagnosis_summary(findings: list, cfl_count: int) -> str:
    """生成简短的诊断总结。"""
    if cfl_count > 10:
        return f"严重 CFL 不稳定（{cfl_count} 次），建议减小 dt 或增大网格间距"
    if findings:
        main = findings[0]
        return f"检测到「{main['signature']}」: {main['suggestion']}"
    return "未检测到已知崩溃模式，PALM 日志无明显错误"
