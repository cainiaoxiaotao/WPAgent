"""provider_palm — PALM 流水线独立函数（已拆分为三个独立阶段）。

提供三个独立的远程执行函数，分别对应 PALMPY、WRF4PALM、PALM 三个阶段。
AI agent 可自主决定只跑其中一个或组合使用。

路径从 user_config.yaml 读取，SSH 复用 ssh_skill_client。
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from agent.events import emit as _emit_event
from app.core.errors import ErrorCodes, ServiceError
from app.core.result import ServiceResult


# ── 阶段 1：PALMPY ────────────────────────────────────────────────────────


def execute_palmpy(case_id: str = "", config_dir: str = "") -> ServiceResult:
    """在远程服务器上单独执行 PALMPY 预处理。

    PALMPY 读取 palmpy.ini（由 generate_palmpy_config 生成），
    将 GIS 静态数据（DEM、土地利用、建筑等）转为 PALM 静态输入文件。

    Args:
        case_id: 案例 ID（用于日志和上下文恢复）。
        config_dir: 本地配置目录，包含 palmpy.ini。

    Returns:
        ServiceResult，data 中包含 palmpy 阶段的状态和输出尾部。
    """
    try:
        exe, env = _connect()
    except Exception as e:
        return ServiceResult.failed(
            ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message=f"SSH failed: {e}", recoverable=True)
        )

    palmpy_dir = env["palmpy_dir"]

    # 上传配置文件
    if config_dir:
        local_file = Path(config_dir) / "palmpy.ini"
        if local_file.exists():
            exe.upload_file(str(local_file), f"{palmpy_dir}/palmpy.ini")

    # 执行（make_static.py 是 PALMPY 入口，需设置 PYTHONPATH 才能 import palmpy 模块）
    _emit_event("palm_phase", {"phase": "palmpy", "status": "started"})
    ec, out, err = exe.execute(
        f"cd '{palmpy_dir}' && PYTHONPATH='{palmpy_dir}':$PYTHONPATH python3 'static generator/make_static.py' palmpy.ini 2>&1",
        timeout=3600,
    )

    if ec != 0:
        tail = (out or err)[-2000:] if (out or err) else ""
        return ServiceResult.failed(
            ServiceError(
                code=ErrorCodes.PROVIDER_RUN_FAILED,
                message="PALMPY 执行失败",
                recoverable=False,
                log_tail=[tail],
            ),
            data={"palmpy": {"ec": ec, "output_tail": tail}},
        )

    _emit_event("palm_phase", {"phase": "palmpy", "status": "completed"})
    return ServiceResult.succeeded(
        message="PALMPY 执行成功",
        data={
            "palmpy": {"ec": ec, "output_tail": (out or err)[-3000:] if (out or err) else ""},
            "palmpy_dir": palmpy_dir,
        },
    )


# ── 阶段 2：WRF4PALM ──────────────────────────────────────────────────────


def execute_wrf4palm(case_id: str = "", config_dir: str = "") -> ServiceResult:
    """在远程服务器上单独执行 WRF4PALM 插值。

    WRF4PALM 读取 wrf4palm.ini（由 generate_wrf4palm_config 生成），
    将 WRF 输出（wrfout）插值到 PALM 的高分辨率网格上。

    Args:
        case_id: 案例 ID（用于日志和上下文恢复）。
        config_dir: 本地配置目录，包含 wrf4palm.ini。

    Returns:
        ServiceResult，data 中包含 wrf4palm 阶段的状态和输出尾部。
    """
    try:
        exe, env = _connect()
    except Exception as e:
        return ServiceResult.failed(
            ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message=f"SSH failed: {e}", recoverable=True)
        )

    wrf4palm_dir = env["wrf4palm_dir"]

    # 上传配置文件
    if config_dir:
        local_file = Path(config_dir) / "wrf4palm.ini"
        if local_file.exists():
            exe.upload_file(str(local_file), f"{wrf4palm_dir}/wrf4palm.ini")

    # 执行
    _emit_event("palm_phase", {"phase": "wrf4palm", "status": "started"})
    ec, out, err = exe.execute(
        f"cd {wrf4palm_dir} && python3 wrf4palm_run.py wrf4palm.ini 2>&1", timeout=3600
    )

    if ec != 0:
        tail = (out or err)[-2000:] if (out or err) else ""
        return ServiceResult.failed(
            ServiceError(
                code=ErrorCodes.PROVIDER_RUN_FAILED,
                message="WRF4PALM 执行失败",
                recoverable=False,
                log_tail=[tail],
            ),
            data={"wrf4palm": {"ec": ec, "output_tail": tail}},
        )

    _emit_event("palm_phase", {"phase": "wrf4palm", "status": "completed"})
    return ServiceResult.succeeded(
        message="WRF4PALM 执行成功",
        data={
            "wrf4palm": {"ec": ec, "output_tail": (out or err)[-3000:] if (out or err) else ""},
            "wrf4palm_dir": wrf4palm_dir,
        },
    )


# ── 阶段 3：PALM 主模拟 ──────────────────────────────────────────────────


def execute_palm(
    case_id: str = "",
    trial_index: int | None = None,
    config_dir: str = "",
) -> ServiceResult:
    """在远程服务器上单独执行 PALM 主模拟。

    PALM 读取 palm_p3d（由 generate_palm_namelist 生成），
    使用 mpirun 运行大涡模拟。完成后将输出归档到 trial_{index:03d}/。

    Args:
        case_id: 案例 ID（用于日志和上下文恢复）。
        trial_index: trial 编号（>= 1），用于结果归档。
        config_dir: 本地配置目录，包含 palm_p3d。

    Returns:
        ServiceResult，data 中包含输出文件列表、关键变量等信息。
    """
    try:
        exe, env = _connect()
    except Exception as e:
        return ServiceResult.failed(
            ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message=f"SSH failed: {e}", recoverable=True)
        )

    palm_run_dir = env["palm_run_dir"]
    palm_binary = env["palm_binary"]
    mpi_ranks = env["mpi_ranks"]

    # 上传 namelist
    if config_dir:
        local_file = Path(config_dir) / "palm_p3d"
        if local_file.exists():
            exe.upload_file(str(local_file), f"{palm_run_dir}/palm_p3d")

    # 确保二进制文件存在
    if not _file_exists(exe, palm_binary):
        return ServiceResult.failed(
            ServiceError(
                code=ErrorCodes.PROVIDER_RUN_FAILED,
                message=f"PALM binary not found: {palm_binary}",
                recoverable=False,
            )
        )

    # 确保 namelist 就绪
    if not _file_exists(exe, f"{palm_run_dir}/palm_p3d"):
        return ServiceResult.failed(
            ServiceError(
                code=ErrorCodes.PROVIDER_RUN_FAILED,
                message="PALM namelist (palm_p3d) not found in run dir",
                recoverable=False,
            )
        )

    # 启动 PALM
    _emit_event("palm_phase", {"phase": "palm", "status": "started"})
    exe.execute(
        f"cd {palm_run_dir} && nohup mpirun -n {mpi_ranks} {palm_binary} palm_p3d "
        "> palm_stdout.log 2>&1 & echo $!"
    )

    # 轮询输出
    palm_pattern = f"{palm_run_dir}/OUTPUT/*"
    count = _poll_palm(exe, palm_pattern, palm_run_dir)
    palm_output_files: list[str] = []

    if count < 0:
        _, runctl_tail, _ = exe.execute(
            "tail -50 {0}/RUN_CONTROL 2>/dev/null || tail -50 {0}/palm_stdout.log 2>/dev/null || echo 'no log'".format(
                palm_run_dir
            )
        )
        return ServiceResult.failed(
            ServiceError(
                code=ErrorCodes.PROVIDER_RUN_FAILED,
                message="PALM job crashed",
                recoverable=False,
                log_tail=[(runctl_tail or "")[-2000:]],
            ),
            data={"palm": {"status": "crashed", "runtime_tail": (runctl_tail or "")[-3000:]}},
        )

    # 收集输出文件
    _, out_list, _ = exe.execute(
        f"find {palm_run_dir} -name '*.nc' -type f 2>/dev/null | sort"
    )
    palm_output_files = [f.strip() for f in out_list.split("\n") if f.strip()]
    _emit_event("palm_phase", {"phase": "palm", "status": "completed"})

    # 归档 trial
    trial_archive = ""
    if trial_index is not None and trial_index >= 1:
        trial_dir = f"{palm_run_dir}/trial_{trial_index:03d}"
        exe.execute(f"mkdir -p {trial_dir}")
        for f in palm_output_files:
            exe.execute(f"cp {f} {trial_dir}/ 2>/dev/null; true")
        exe.execute(f"cp {palm_run_dir}/RUN_CONTROL {trial_dir}/ 2>/dev/null; true")
        exe.execute(f"cp {palm_run_dir}/palm_stdout.log {trial_dir}/ 2>/dev/null; true")
        exe.execute(f"cp {palm_run_dir}/palm_p3d {trial_dir}/ 2>/dev/null; true")
        trial_archive = trial_dir

    # 检查关键变量
    key_vars_found: list[str] = []
    if palm_output_files:
        _, var_check, _ = exe.execute(
            "python3 -c \"import xarray as xr; ds=xr.open_dataset('{}'); "
            "print([v for v in ['u','v','w','theta'] if v in ds.variables])\" 2>/dev/null".format(
                palm_output_files[0]
            )
        )
        if var_check and var_check.strip():
            key_vars_found = [v.strip(" '[]") for v in var_check.strip().split(",")]

    return ServiceResult.succeeded(
        message=f"PALM 模拟完成: {len(palm_output_files)} 个输出文件",
        data={
            "palm": {
                "output_count": len(palm_output_files),
                "output_files": palm_output_files[:20],
                "key_vars_found": key_vars_found,
                "palm_run_dir": palm_run_dir,
                "trial_archive": trial_archive,
            }
        },
        artifacts=[f"art_palm_output_{case_id}"] if case_id else [],
    )


# ── 内部辅助 ──────────────────────────────────────────────────────────────


def _connect() -> tuple[Any, dict[str, Any]]:
    """从 user_config.yaml 读取配置，建立 SSH 连接，返回 (exe, env)。"""
    cfg_path = Path(__file__).resolve().parent.parent.parent / "config" / "user_config.yaml"
    if not cfg_path.exists():
        raise RuntimeError(f"配置文件不存在: {cfg_path}")
    try:
        import yaml
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    except ImportError:
        import json
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))

    server_cfg = raw.get("server", {})
    palm_cfg = raw.get("palm", {})
    wrf_cfg = raw.get("wrf", {})

    wrf_home = wrf_cfg.get("home", "/home/zuofengtao/Build_WRF")
    palm_home = palm_cfg.get("home", f"{wrf_home}/PALM")

    nc_lib = f"{wrf_home}/LIBRARIES/netcdf/lib"
    mp_bin = f"{wrf_home}/LIBRARIES/mpich/bin"

    ssh_alias = server_cfg.get("ssh_alias", "wrf-server")
    from app.services.ssh_skill_client import get_shared_client
    exe = get_shared_client(ssh_alias)
    exe._env = f"export LD_LIBRARY_PATH={nc_lib}:$LD_LIBRARY_PATH && export PATH={mp_bin}:$PATH && "

    env = {
        "palm_home": palm_home,
        "palmpy_dir": _resolve_rel_path(palm_home, palm_cfg.get("palmpy_dir", "PALMPY")),
        "wrf4palm_dir": _resolve_rel_path(palm_home, palm_cfg.get("wrf4palm_dir", "WRF4PALM")),
        "palm_run_dir": _resolve_rel_path(palm_home, palm_cfg.get("palm_run_dir", "PALM/current_run")),
        "palm_binary": _resolve_rel_path(palm_home, palm_cfg.get("palm_binary", "PALM/current_run/palm")),
        "mpi_ranks": palm_cfg.get("mpi_ranks", 8),
        "palmpy_parallel": palm_cfg.get("palmpy_parallel", True),
    }
    return exe, env


def _resolve_rel_path(base: str, path: str) -> str:
    """若 path 为相对路径则拼接 base，绝对路径原样返回。"""
    if path.startswith("/"):
        return path
    return f"{base}/{path}"


def _file_exists(exe, path: str) -> bool:
    ec, out, _ = exe.execute(f"test -f {path} && echo OK || echo MISSING")
    return "OK" in out


def _poll_palm(exe, output_pattern: str, palm_run_dir: str, timeout: int = 7200, interval: int = 30):
    """轮询等待 PALM 模拟完成。检测到 .nc 输出文件即结束。

    会尝试从 palm_p3d 读取 end_time 计算进度百分比。
    发射事件: palm_progress {percent, progress_line, current_time?, elapsed?, eta?}
    """
    deadline = time.time() + timeout
    dead_count = 0
    poll_start = time.time()

    # 读取 end_time 用于百分比计算
    total_seconds = 0
    _, end_out, _ = exe.execute(
        f"grep -i 'end_time' {palm_run_dir}/palm_p3d 2>/dev/null | head -1 "
        "| sed 's/.*=[[:space:]]*\\([0-9.]*\\).*/\\1/'"
    )
    try:
        total_seconds = float(end_out.strip()) if end_out.strip() else 0
    except ValueError:
        total_seconds = 0

    while time.time() < deadline:
        _, count_out, _ = exe.execute(
            f"find {output_pattern} -name '*.nc' -type f 2>/dev/null | wc -l"
        )
        count = int(count_out.strip()) if count_out.strip().isdigit() else 0
        if count > 0:
            _emit_event("palm_progress", {"percent": 100, "done": True})
            return count

        _, proc_out, _ = exe.execute(
            "pgrep -f 'mpirun.*palm' 2>/dev/null || echo 'not running'"
        )
        if "not running" in proc_out:
            dead_count += 1
            if dead_count >= 2:
                _emit_event("palm_progress", {"percent": -1, "error": "process dead"})
                return -1
        else:
            dead_count = 0
            _, runctl, _ = exe.execute(
                f"grep -E 'Time:|Progress:' {palm_run_dir}/RUN_CONTROL 2>/dev/null | tail -1"
            )
            if runctl.strip():
                # 解析进度: 尝试从 "Time: 1234.56" 提取秒数
                percent = 0.0
                import re as _re
                tm = _re.search(r"[Tt]ime:\s*([0-9.]+)", runctl)
                if tm and total_seconds > 0:
                    current_sec = float(tm.group(1))
                    percent = round(current_sec / total_seconds * 100, 1)
                elif _re.search(r"[Pp]rogress:\s*(\d+)/(\d+)", runctl):
                    pm = _re.search(r"[Pp]rogress:\s*(\d+)/(\d+)", runctl)
                    percent = round(int(pm.group(1)) / int(pm.group(2)) * 100, 1)

                elapsed = int(time.time() - poll_start)
                evt = {
                    "progress_line": runctl.strip(),
                    "percent": percent,
                    "elapsed": elapsed,
                }
                if total_seconds > 0 and percent > 0:
                    remaining = (100 - percent) / percent * elapsed if percent > 0 else 0
                    evt["eta"] = int(remaining)
                _emit_event("palm_progress", evt)

        time.sleep(interval)

    return 0
