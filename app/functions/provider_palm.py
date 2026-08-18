"""provider_palm — PALM 流水线独立函数（已拆分为三个独立阶段）。

提供三个独立的远程执行函数，分别对应 PALMPY、WRF4PALM、PALM 三个阶段。
AI agent 可自主决定只跑其中一个或组合使用。

路径从 user_config.yaml 读取，SSH 复用 ssh_skill_client。
"""

from __future__ import annotations

import configparser
import json
import shlex
import time
from pathlib import Path
from typing import Any

from agent.events import emit as _emit_event
from agent.output import info
from app.core.errors import ErrorCodes, ServiceError
from app.core.result import ServiceResult


def _failed(
    message: str,
    *,
    data: dict[str, Any] | None = None,
    recoverable: bool = False,
) -> ServiceResult:
    """Build one consistent PALM provider failure result."""
    return ServiceResult.failed(
        ServiceError(
            code=ErrorCodes.PROVIDER_RUN_FAILED,
            message=message,
            recoverable=recoverable,
        ),
        data=data,
    )


def _format_duration(seconds: int | float) -> str:
    seconds = max(0, int(seconds or 0))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def _progress_bar(percent: float, width: int = 20) -> str:
    safe_percent = min(100.0, max(0.0, float(percent or 0.0)))
    filled = int(round(width * safe_percent / 100.0))
    return "#" * filled + "-" * (width - filled)


def _software_progress_log(
    name: str,
    percent: float,
    *,
    elapsed: int = 0,
    eta: int = 0,
    status: str = "",
    outputs: int | None = None,
    error: str = "",
) -> None:
    parts = [
        f"[SOFTWARE] name={name} action=run",
        f"[{_progress_bar(percent)}]",
        f"{min(100.0, max(0.0, float(percent or 0.0))):.1f}%",
    ]
    if status:
        parts.append(f"status={status}")
    if elapsed:
        parts.append(f"elapsed={_format_duration(elapsed)}")
    if eta:
        parts.append(f"eta={_format_duration(eta)}")
    if outputs is not None:
        parts.append(f"outputs={outputs}")
    if error:
        parts.append(f"error={json.dumps(error, ensure_ascii=False)}")
    info(" ".join(parts))


def _build_palm_launch_command(
    *,
    palm_run_dir: str,
    palm_home: str,
    palmrun_path: str,
    run_id: str,
    palm_config_identifier: str,
    palm_activation: str,
    mpi_ranks: int,
    log_path: str,
) -> str:
    """生成 PALM 启动命令，并显式指定 PALM 配置所在的 HOME。

    PALM 25.x 的 palmrun 用 -X 指定总核心数、-T 指定每节点 MPI 任务数；
    它不识别 -Y（处理器网格由 namelist &parallel_parameters 或 PALM 自动分解）。
    """
    run_env = (
        f"HOME={_q(palm_home.rstrip('/'))} "
        f"PALM_HOME={_q(palm_home.rstrip('/'))}"
    )
    palmrun_cmd = (
        f"env {run_env} {_q(palmrun_path)} "
        f"-r {_q(run_id)} -c {_q(palm_config_identifier)} "
        f"-a {_q(palm_activation)} -X {int(mpi_ranks)} -T {int(mpi_ranks)} "
        f"-v > {_q(log_path)} 2>&1 < /dev/null"
    )
    return (
        f"cd {_q(palm_run_dir)} && "
        "bash -lc "
        + _q(
            f"nohup setsid {palmrun_cmd} & "
            "pid=$!; disown $pid 2>/dev/null || true; echo $pid; exit 0"
        )
    )


def _detect_remote_core_count(exe) -> int | None:
    """探测远程 CPU 核心数（nproc），失败或不可用时返回 None。"""
    try:
        ec, out, _ = exe.execute("nproc", timeout=10)
        if ec == 0 and (out or "").strip().isdigit():
            return int(out.strip())
    except Exception:
        pass
    return None


def _select_palm_mpi_layout(
    nx: int,
    ny: int,
    psolver: str,
    max_ranks: int,
) -> dict[str, Any]:
    """按"尽可能多用"原则选择最优 PALM 处理器布局。

    枚举 npex×npey ≤ max_ranks 且满足求解器分解约束的组合，
    优先选 mpi_ranks=npex×npey 最大者；找不到 >1 的布局时回退 (1,1)。
    """
    nx_points = nx + 1
    ny_points = ny + 1
    psolver = (psolver or "").strip().lower()
    best: tuple[int, int, int] | None = None
    for npex in range(1, max_ranks + 1):
        for npey in range(1, max_ranks + 1):
            ranks = npex * npey
            if ranks > max_ranks:
                continue
            if nx_points % npex != 0 or ny_points % npey != 0:
                continue
            if psolver == "poisfft" and nx_points % 2 != 0:
                continue
            if best is None or ranks > best[0] or (
                ranks == best[0] and abs(npex - npey) < abs(best[1] - best[2])
            ):
                best = (ranks, npex, npey)
    if best is None:
        return {"npex": 1, "npey": 1, "mpi_ranks": 1, "found": False}
    return {"npex": best[1], "npey": best[2], "mpi_ranks": best[0], "found": True}


# ── 阶段 1：PALMPY ────────────────────────────────────────────────────────


def execute_palmpy(
    case_id: str = "",
    config_dir: str = "",
    software_run_id: str = "",
) -> ServiceResult:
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
    try:
        remote_run_dir = _prepare_remote_run(
            exe, env, software_run_id or case_id, "palmpy"
        )
    except Exception as exc:
        return _failed(str(exc), recoverable=True)
    local_file = Path(config_dir) / "palmpy.ini"
    if not local_file.is_file():
        return _failed(f"PALMPY 配置不存在: {local_file}")
    remote_config = f"{remote_run_dir}/palmpy.ini"
    if not exe.upload_file(str(local_file), remote_config):
        return _failed("PALMPY 配置上传失败", recoverable=True)

    parser = configparser.ConfigParser()
    parser.read(local_file, encoding="utf-8")
    case_name = parser.get("settings", "casename", fallback="").strip()
    input_dir = parser.get("paths", "inputfilepath", fallback="").strip()
    required_inputs: list[str] = []
    for option, enabled in (
        ("dhm", parser.getboolean("domain_0", "doterrain", fallback=False)),
        ("bb", parser.getboolean("domain_0", "dolandcover", fallback=False)),
        (
            "gebaeudefoots",
            parser.getboolean("domain_0", "dobuildings_2d", fallback=False)
            or parser.getboolean("domain_0", "dobuildings_3d", fallback=False),
        ),
    ):
        value = parser.get("paths", option, fallback="").strip()
        if enabled and value:
            required_inputs.append(
                value if value.startswith("/") else f"{input_dir.rstrip('/')}/{value}"
            )
    missing_inputs = _missing_remote_files(exe, required_inputs)
    if missing_inputs:
        return _failed(
            message="PALMPY 运行输入不完整",
            data={
                "palmpy": {
                    "ec": -1,
                    "missing_inputs": missing_inputs,
                    "remote_run_dir": remote_run_dir,
                }
            },
        )

    _emit_event("palm_phase", {"phase": "palmpy", "status": "started"})
    log_path = f"{remote_run_dir}/palmpy.log"
    command = (
        f"cd {_q(remote_run_dir)} && mkdir -p tmp && "
        f"PYTHONPATH={_q(palmpy_dir)}:$PYTHONPATH "
        f"{_q(env['palmpy_python'])} {_q(f'{palmpy_dir}/static generator/make_static.py')} palmpy.ini "
        f"> {_q(log_path)} 2>&1; rc=$?; tail -200 {_q(log_path)}; exit $rc"
    )
    ec, out, err = exe.execute(
        command,
        timeout=env["palmpy_timeout_seconds"],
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
            data={
                "palmpy": {
                    "ec": ec,
                    "output_tail": tail,
                    "remote_run_dir": remote_run_dir,
                    "log_paths": [log_path],
                }
            },
        )

    building_expected = (
        parser.getboolean("domain_0", "dobuildings_2d", fallback=False)
        or parser.getboolean("domain_0", "dobuildings_3d", fallback=False)
    )
    expected_output = f"{remote_run_dir}/{case_name}_static" if case_name else ""
    verification = _verify_remote_palm_static_driver(
        exe,
        expected_output,
        building_expected=building_expected,
    )
    repair_report: dict[str, Any] | None = None
    verification_errors = list(verification.get("errors") or [])
    if (
        not verification["passed"]
        and expected_output
        and "surface_fraction is all zero or empty" in verification_errors
    ):
        repair_report = _repair_remote_palm_static_surface_fraction(exe, expected_output)
        if repair_report.get("passed"):
            repaired_verification = _verify_remote_palm_static_driver(
                exe,
                expected_output,
                building_expected=building_expected,
            )
            repaired_verification["auto_repair"] = repair_report
            repaired_verification["pre_repair_verification"] = verification
            verification = repaired_verification
    if not verification["passed"]:
        return _failed(
            message="PALMPY 进程已退出，但静态驱动产物未通过验收",
            data={
                "palmpy": {
                    "ec": ec,
                    "output_tail": (out or err)[-3000:] if (out or err) else "",
                    "remote_run_dir": remote_run_dir,
                    "log_paths": [log_path],
                    "output_verification": verification,
                    "auto_repair": repair_report,
                }
            },
        )

    _emit_event("palm_phase", {"phase": "palmpy", "status": "completed"})
    return ServiceResult.succeeded(
        message=(
            "PALMPY 执行成功，已自动修复 static driver surface_fraction"
            if repair_report and repair_report.get("passed")
            else "PALMPY 执行成功"
        ),
        data={
            "palmpy": {
                "ec": ec,
                "output_tail": (out or err)[-3000:] if (out or err) else "",
                "output_verification": verification,
                "auto_repair": repair_report,
            },
            "palmpy_dir": remote_run_dir,
            "remote_run_dir": remote_run_dir,
            "output_files": [expected_output],
            "primary_output": expected_output,
            "log_paths": [log_path],
        },
    )


# ── 阶段 2：WRF4PALM ──────────────────────────────────────────────────────


def execute_wrf4palm(
    case_id: str = "",
    config_dir: str = "",
    software_run_id: str = "",
    input_remote_paths: list[str] | None = None,
) -> ServiceResult:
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

    wrf4palm_entry = env["wrf4palm_entry"]
    try:
        remote_run_dir = _prepare_remote_run(
            exe, env, software_run_id or case_id, "wrf4palm"
        )
    except Exception as exc:
        return _failed(str(exc), recoverable=True)
    local_file = Path(config_dir) / "wrf4palm.ini"
    if not local_file.is_file():
        return _failed(f"WRF4PALM 配置不存在: {local_file}")
    remote_config = f"{remote_run_dir}/wrf4palm.ini"
    if not exe.upload_file(str(local_file), remote_config):
        return _failed("WRF4PALM 配置上传失败", recoverable=True)

    remote_wrf_input = f"{remote_run_dir}/wrf_output"
    copy_result = _copy_remote_inputs(
        exe,
        input_remote_paths or [],
        remote_wrf_input,
        file_pattern="wrfout*",
    )
    if copy_result["file_count"] == 0:
        return _failed(
            message="WRF4PALM 没有可用的 wrfout 输入",
            data={
                "wrf4palm": {
                    "ec": -1,
                    "remote_run_dir": remote_run_dir,
                    "input_copy": copy_result,
                }
            },
        )
    input_contract = _verify_wrf4palm_time_contract(
        exe,
        local_file,
        remote_wrf_input,
    )
    copy_result["contract"] = input_contract
    if not input_contract["passed"]:
        return _failed(
            message="WRF4PALM 的 WRF 输入时间覆盖不满足配置",
            data={
                "wrf4palm": {
                    "ec": -1,
                    "remote_run_dir": remote_run_dir,
                    "input_copy": copy_result,
                }
            },
        )

    _emit_event("palm_phase", {"phase": "wrf4palm", "status": "started"})
    log_path = f"{remote_run_dir}/wrf4palm.log"
    ec, out, err = exe.execute(
        (
            f"cd {_q(remote_run_dir)} && "
            f"python3 {_q(wrf4palm_entry)} wrf4palm.ini "
            f"> {_q(log_path)} 2>&1; rc=$?; tail -200 {_q(log_path)}; exit $rc"
        ),
        timeout=env["wrf4palm_timeout_seconds"],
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
            data={
                "wrf4palm": {
                    "ec": ec,
                    "output_tail": tail,
                    "remote_run_dir": remote_run_dir,
                    "log_paths": [log_path],
                }
            },
        )

    _, generated_out, _ = exe.execute(
        f"find {_q(remote_run_dir)} -maxdepth 2 -type f "
        r"\( -iname '*dynamic*' -o -iname '*initial*' -o -iname '*boundary*' \) "
        "-size +0c 2>/dev/null | sort"
    )
    output_files = [
        line.strip()
        for line in (generated_out or "").splitlines()
        if line.strip() and line.strip() != remote_config
    ]
    output_repairs = {
        path: _repair_remote_palm_dynamic_driver(exe, path)
        for path in output_files
    }
    output_verifications = {
        path: _verify_remote_palm_dynamic_driver(exe, path)
        for path in output_files
    }
    verified_outputs = [
        path
        for path, verification in output_verifications.items()
        if verification["passed"]
    ]
    if not verified_outputs:
        return _failed(
            message="WRF4PALM 进程已退出，但动态驱动产物未通过验收",
            data={
                "wrf4palm": {
                    "ec": ec,
                    "output_tail": (out or err)[-3000:] if (out or err) else "",
                    "remote_run_dir": remote_run_dir,
                    "candidate_outputs": output_files,
                    "output_repairs": output_repairs,
                    "output_verifications": output_verifications,
                    "log_paths": [log_path],
                }
            },
        )

    _emit_event("palm_phase", {"phase": "wrf4palm", "status": "completed"})
    return ServiceResult.succeeded(
        message="WRF4PALM 执行成功",
        data={
            "wrf4palm": {
                "ec": ec,
                "output_tail": (out or err)[-3000:] if (out or err) else "",
                "input_copy": copy_result,
                "output_repairs": output_repairs,
                "output_verifications": output_verifications,
            },
            "wrf4palm_dir": remote_run_dir,
            "remote_run_dir": remote_run_dir,
            "output_files": verified_outputs,
            "primary_output": verified_outputs[0],
            "log_paths": [log_path],
        },
    )


# ── 阶段 3：PALM 主模拟 ──────────────────────────────────────────────────


def execute_palm(
    case_id: str = "",
    trial_index: int | None = None,
    config_dir: str = "",
    software_run_id: str = "",
    input_remote_paths_by_type: dict[str, list[str]] | None = None,
    mpi_ranks_override: int | None = None,
) -> ServiceResult:
    """在远程服务器上单独执行 PALM 主模拟。

    PALM 读取 palm_p3d（由 generate_palm_namelist 生成），
    使用 mpirun 运行大涡模拟，并把结果保存在本 SoftwareRun 独立目录。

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

    run_id = _safe_remote_name(software_run_id or case_id)
    if not run_id:
        return _failed("software_run_id 不能为空")
    palm_run_dir = f"{env['palm_jobs_dir'].rstrip('/')}/{run_id}"
    input_dir = f"{palm_run_dir}/INPUT"
    monitoring_dir = f"{palm_run_dir}/MONITORING"
    output_dir = f"{palm_run_dir}/OUTPUT"
    palmrun_path = env["palmrun_path"]
    palm_config_identifier = env["palm_config_identifier"]
    palm_config_path = env["palm_config_path"]
    palm_home = env["palm_home"].rstrip("/")
    palm_activation = env["palm_activation"]
    configured_ranks = int(env["mpi_ranks"])
    remote_cores = _detect_remote_core_count(exe)
    mpi_ranks = int(mpi_ranks_override) if mpi_ranks_override else 0
    prepare_ec, prepare_out, prepare_err = exe.execute(
        f"rm -rf {_q(palm_run_dir)} && "
        f"mkdir -p {_q(input_dir)} {_q(monitoring_dir)} {_q(output_dir)}"
    )
    if prepare_ec != 0:
        return _failed(
            f"PALM 独立运行目录创建失败: {prepare_err or prepare_out}",
            recoverable=True,
        )

    local_file = Path(config_dir) / "palm_p3d"
    if not local_file.is_file():
        return _failed(f"PALM namelist 不存在: {local_file}")

    # 按"尽可能多用"原则测算最优处理器布局：
    # 上限 = 远程核心数（或 override / 配置值），网格分解约束内取最大并行度。
    npex = npey = 1
    try:
        palm_contract = _read_palm_namelist_contract(local_file)
    except ValueError:
        palm_contract = None
    if palm_contract is not None:
        max_ranks = mpi_ranks or remote_cores or configured_ranks
        layout = _select_palm_mpi_layout(
            palm_contract["nx"],
            palm_contract["ny"],
            palm_contract["psolver"],
            max_ranks,
        )
        npex, npey = layout["npex"], layout["npey"]
        mpi_ranks = npex * npey
    else:
        mpi_ranks = mpi_ranks or configured_ranks
        npex = mpi_ranks
        npey = 1
    remote_namelist = f"{input_dir}/{run_id}_p3d"
    if not exe.upload_file(str(local_file), remote_namelist):
        return _failed("PALM namelist 上传失败", recoverable=True)

    staged_inputs = _stage_palm_driver_inputs(
        exe,
        input_remote_paths_by_type or {},
        input_dir,
        run_id,
    )
    if not staged_inputs["passed"]:
        return _failed(
            message="PALM 静态或动态驱动输入暂存失败",
            data={"palm": {"remote_run_dir": palm_run_dir, "input_copy": staged_inputs}},
        )
    auxiliary_inputs = _stage_palm_auxiliary_inputs(
        exe,
        local_file,
        env,
        input_dir,
        run_id,
    )
    staged_inputs["auxiliary"] = auxiliary_inputs
    if not auxiliary_inputs["passed"]:
        return _failed(
            message="PALM namelist 所需公共输入暂存失败",
            data={
                "palm": {
                    "remote_run_dir": palm_run_dir,
                    "input_copy": staged_inputs,
                }
            },
        )
    input_contract = _verify_palm_input_contract(
        exe,
        local_file,
        staged_inputs["files"]["palm_static_driver"],
        staged_inputs["files"]["palm_dynamic_driver"],
    )
    staged_inputs["contract"] = input_contract
    if not input_contract["passed"]:
        return _failed(
            message="PALM namelist 与静态或动态驱动不一致",
            data={
                "palm": {
                    "remote_run_dir": palm_run_dir,
                    "input_copy": staged_inputs,
                }
            },
        )
    parallel_contract = _verify_palm_parallel_contract(
        local_file, int(mpi_ranks), npex=npex, npey=npey
    )
    staged_inputs["parallel_contract"] = parallel_contract
    if not parallel_contract["passed"]:
        return _failed(
            message="PALM namelist 与求解器或 MPI 分解不一致",
            data={
                "palm": {
                    "remote_run_dir": palm_run_dir,
                    "input_copy": staged_inputs,
                }
            },
        )

    # palmrun 负责按服务器配置装载可执行文件、RRTMG 和标准 I/O 映射。
    if not _file_exists(exe, palmrun_path):
        return ServiceResult.failed(
            ServiceError(
                code=ErrorCodes.PROVIDER_RUN_FAILED,
                message=f"palmrun not found: {palmrun_path}",
                recoverable=False,
            )
        )

    if not _file_exists(exe, remote_namelist):
        return ServiceResult.failed(
            ServiceError(
                code=ErrorCodes.PROVIDER_RUN_FAILED,
                message=f"PALM namelist not found: {remote_namelist}",
                recoverable=False,
            )
        )
    if not _file_exists(exe, palm_config_path):
        return ServiceResult.failed(
            ServiceError(
                code=ErrorCodes.PROVIDER_RUN_FAILED,
                message=f"PALM config not found: {palm_config_path}",
                recoverable=False,
            )
        )
    runtime_config_path = f"{palm_run_dir}/.palm.config.{palm_config_identifier}"
    cfg_ec, cfg_out, cfg_err = exe.execute(
        f"cp {_q(palm_config_path)} {_q(runtime_config_path)}"
    )
    if cfg_ec != 0:
        return _failed(
            message=f"PALM config 暂存失败: {cfg_err or cfg_out}",
            data={"palm": {"remote_run_dir": palm_run_dir}},
            recoverable=True,
        )

    # 使用服务器已经验证成功的 palmrun 标准入口，避免绕过其 I/O 和依赖装载。
    _emit_event("palm_phase", {"phase": "palm", "status": "started"})
    log_path = f"{monitoring_dir}/wpagent_palmrun.log"
    launch_command = _build_palm_launch_command(
        palm_run_dir=palm_run_dir,
        palm_home=palm_home,
        palmrun_path=palmrun_path,
        run_id=run_id,
        palm_config_identifier=palm_config_identifier,
        palm_activation=palm_activation,
        mpi_ranks=mpi_ranks,
        log_path=log_path,
    )
    launch_ec, launch_out, launch_err = exe.execute(launch_command, timeout=60)
    if launch_ec != 0 or not (launch_out or "").strip():
        return _failed(
            message=f"PALM 启动失败: {launch_err or launch_out}",
            data={"palm": {"remote_run_dir": palm_run_dir}},
        )
    process_id = (launch_out or "").strip().splitlines()[-1]

    count = _poll_palm(
        exe,
        palm_run_dir,
        process_id=process_id,
        run_id=run_id,
        timeout=env["palm_timeout_seconds"],
        interval=env["palm_poll_interval_seconds"],
    )
    palm_output_files: list[str] = []

    if count <= 0:
        _, runctl_tail, _ = exe.execute(
            f"tail -50 {_q(log_path)} 2>/dev/null; "
            f"find {_q(monitoring_dir)} -maxdepth 1 -type f -name "
            f"{_q(f'{run_id}_rc*')} -exec tail -50 {{}} \\; 2>/dev/null"
        )
        return ServiceResult.failed(
            ServiceError(
                code=ErrorCodes.PROVIDER_RUN_FAILED,
                message="PALM 作业失败或在超时时间内未形成有效输出",
                recoverable=False,
                log_tail=[(runctl_tail or "")[-2000:]],
            ),
            data={
                "palm": {
                    "status": "crashed" if count < 0 else "timeout",
                    "runtime_tail": (runctl_tail or "")[-3000:],
                    "remote_run_dir": palm_run_dir,
                    "process_id": process_id,
                    "log_paths": [
                        log_path,
                        monitoring_dir,
                    ],
                }
            },
        )

    # 收集输出文件
    _, out_list, _ = exe.execute(
        f"find {_q(output_dir)} -name '*.nc' -type f -size +0c 2>/dev/null | sort"
    )
    palm_output_files = [f.strip() for f in out_list.split("\n") if f.strip()]
    verified_output_files = [
        path
        for path in palm_output_files
        if _verify_remote_netcdf(exe, path)["passed"]
    ]
    if not verified_output_files:
        return _failed(
            message="PALM 已结束，但没有通过 NetCDF 可读性验收的输出",
            data={
                "palm": {
                    "status": "output_validation_failed",
                    "remote_run_dir": palm_run_dir,
                    "process_id": process_id,
                    "candidate_outputs": palm_output_files,
                    "log_paths": [log_path, monitoring_dir],
                }
            },
        )
    palm_output_files = verified_output_files
    _emit_event("palm_phase", {"phase": "palm", "status": "completed"})

    trial_archive = palm_run_dir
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
                "process_id": process_id,
                "input_copy": staged_inputs,
                "log_paths": [
                    log_path,
                    monitoring_dir,
                ],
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

    palm_cfg = raw.get("palm", {})
    wrf_cfg = raw.get("wrf", {})

    wrf_home = wrf_cfg.get("home", "/home/user/Build_WRF")
    palm_home = palm_cfg.get("home", f"{wrf_home}/PALM")

    from app.services.ssh_skill_client import get_shared_client
    exe = get_shared_client()
    # PALM was built against the server system OpenMPI. Do not inherit WRF's
    # MPICH PATH/LD_LIBRARY_PATH on this shared SSH client.
    exe._env = ""

    wrf4palm_dir = _resolve_rel_path(
        palm_home,
        palm_cfg.get("wrf4palm_dir", "WRF4PALM"),
    )
    palm_jobs_dir = _resolve_rel_path(
        palm_home,
        palm_cfg.get("palm_jobs_dir", "JOBS"),
    )
    env = {
        "palm_home": palm_home,
        "palmpy_dir": _resolve_rel_path(palm_home, palm_cfg.get("palmpy_dir", "PALMPY")),
        "wrf4palm_dir": wrf4palm_dir,
        "wrf4palm_entry": _resolve_rel_path(
            wrf4palm_dir,
            palm_cfg.get("wrf4palm_entry", "run_config_wrf4palm.py"),
        ),
        "palmrun_path": _resolve_rel_path(
            palm_home,
            palm_cfg.get("palmrun_path", "bin/palmrun"),
        ),
        "palm_config_identifier": str(
            palm_cfg.get("palm_config_identifier", "default")
        ),
        "palm_config_path": f"{palm_home}/.palm.config."
        f"{palm_cfg.get('palm_config_identifier', 'default')}",
        "palm_jobs_dir": palm_jobs_dir,
        "palm_activation": str(palm_cfg.get("palm_activation", "d3#")),
        "palmpy_python": str(palm_cfg.get("palmpy_python", "python3")),
        "rrtmg_lw_path": _resolve_rel_path(
            palm_home,
            palm_cfg.get("rrtmg_lw_path", "SHARED_INPUTS/RRTMG_LW"),
        ),
        "rrtmg_sw_path": _resolve_rel_path(
            palm_home,
            palm_cfg.get("rrtmg_sw_path", "SHARED_INPUTS/RRTMG_SW"),
        ),
        "remote_runs_root": f"{wrf_home.rstrip('/')}/palm_runs",
        "mpi_ranks": palm_cfg.get("mpi_ranks", 8),
        "palmpy_parallel": palm_cfg.get("palmpy_parallel", True),
        "palmpy_timeout_seconds": int(
            palm_cfg.get("palmpy_timeout_seconds", 21600)
        ),
        "wrf4palm_timeout_seconds": int(
            palm_cfg.get("wrf4palm_timeout_seconds", 21600)
        ),
        "palm_timeout_seconds": int(
            palm_cfg.get("palm_timeout_seconds", 86400)
        ),
        "palm_poll_interval_seconds": int(
            palm_cfg.get("palm_poll_interval_seconds", 30)
        ),
    }
    return exe, env


def _resolve_rel_path(base: str, path: str) -> str:
    """若 path 为相对路径则拼接 base，绝对路径原样返回。"""
    if path.startswith("/"):
        return path
    return f"{base}/{path}"


def _q(value: str) -> str:
    """Quote one value for a POSIX remote shell."""
    return shlex.quote(str(value))


def _safe_remote_name(value: str) -> str:
    """Return a path-safe identifier used for one isolated remote run."""
    return "".join(ch for ch in str(value) if ch.isalnum() or ch in "_-")


def _prepare_remote_run(exe, env: dict[str, Any], run_key: str, phase: str) -> str:
    """Create a clean, phase-specific remote directory for one SoftwareRun."""
    safe_key = _safe_remote_name(run_key)
    if not safe_key:
        raise ValueError("software_run_id 不能为空")
    remote_run_dir = f"{env['remote_runs_root'].rstrip('/')}/{safe_key}/{phase}"
    ec, out, err = exe.execute(
        f"rm -rf {_q(remote_run_dir)} && mkdir -p {_q(remote_run_dir)}"
    )
    if ec != 0:
        raise RuntimeError(f"远程运行目录创建失败: {err or out}")
    return remote_run_dir


def _missing_remote_files(exe, paths: list[str]) -> list[str]:
    """Return required remote files that are missing or empty."""
    missing: list[str] = []
    for path in paths:
        _, out, _ = exe.execute(
            f"test -s {_q(path)} && echo OK || echo MISSING"
        )
        if "OK" not in out:
            missing.append(path)
    return missing


def _verify_remote_netcdf(exe, path: str) -> dict[str, Any]:
    """Verify that a remote output exists and can be opened as NetCDF."""
    if not path:
        return {"passed": False, "path": path, "reason": "empty output path"}
    ec, out, err = exe.execute(
        "python3 -c "
        + _q(
            "from netCDF4 import Dataset; "
            f"p={path!r}; d=Dataset(p); "
            "print(len(d.dimensions), len(d.variables)); d.close()"
        )
    )
    return {
        "passed": ec == 0,
        "path": path,
        "inspection": (out or err or "").strip()[-500:],
    }


def _verify_remote_palm_dynamic_driver(exe, path: str) -> dict[str, Any]:
    """Verify that a PALM dynamic driver has usable atmospheric values."""
    base = _verify_remote_netcdf(exe, path)
    if not base["passed"]:
        return base
    required_vars = [
        "init_atmosphere_u",
        "init_atmosphere_v",
        "init_atmosphere_w",
        "init_atmosphere_pt",
        "init_atmosphere_qv",
    ]
    script = "\n".join([
        "import json",
        "import numpy as np",
        "from netCDF4 import Dataset",
        f"path = {path!r}",
        f"required_vars = {required_vars!r}",
        "errors = []",
        "warnings = []",
        "stats = {}",
        "with Dataset(path) as ds:",
        "    names = set(ds.variables)",
        "    missing = sorted(set(required_vars) - names)",
        "    if missing:",
        "        errors.append('dynamic variables missing: ' + ', '.join(missing))",
        "    for name in required_vars:",
        "        if name not in ds.variables:",
        "            continue",
        "        var = ds.variables[name]",
        "        fill = getattr(var, '_FillValue', None)",
        "        var.set_auto_maskandscale(False)",
        "        values = np.asarray(var[:])",
        "        total = int(values.size)",
        "        if total == 0:",
        "            stats[name] = {'total': 0, 'valid': 0}",
        "            errors.append(name + ' has no values')",
        "            continue",
        "        valid = np.isfinite(values) if np.issubdtype(values.dtype, np.floating) else np.ones(values.shape, dtype=bool)",
        "        if fill is not None:",
        "            try:",
        "                valid = valid & (values != fill)",
        "            except Exception:",
        "                pass",
        "        valid_count = int(valid.sum())",
        "        fraction = valid_count / total if total else 0.0",
        "        good = values[valid]",
        "        stat = {'shape': list(values.shape), 'total': total, 'valid': valid_count, 'valid_fraction': fraction, 'fill_value': str(fill) if fill is not None else None}",
        "        if good.size:",
        "            stat.update({'min': float(np.min(good)), 'max': float(np.max(good)), 'mean': float(np.mean(good))})",
        "        stats[name] = stat",
        "        if valid_count == 0:",
        "            errors.append(name + ' has no valid non-fill values')",
        "        elif fraction < 0.8:",
        "            warnings.append(name + f' valid_fraction={fraction:.3f}')",
        "        if good.size and name in {'init_atmosphere_u', 'init_atmosphere_v'} and float(np.nanmax(np.abs(good))) > 80.0:",
        "            errors.append(name + ' outside plausible wind range +/-80 m/s')",
        "        if good.size and name == 'init_atmosphere_w' and float(np.nanmax(np.abs(good))) > 20.0:",
        "            errors.append(name + ' outside plausible vertical wind range +/-20 m/s')",
        "        if good.size and name == 'init_atmosphere_pt' and (float(np.nanmin(good)) < 150.0 or float(np.nanmax(good)) > 380.0):",
        "            errors.append(name + ' outside plausible potential temperature range 150-380 K')",
        "        if good.size and name == 'init_atmosphere_qv' and (float(np.nanmin(good)) < 0.0 or float(np.nanmax(good)) > 0.08):",
        "            errors.append(name + ' outside plausible water vapor range 0-0.08 kg/kg')",
        "print(json.dumps({'passed': not errors, 'errors': errors, 'warnings': warnings, 'stats': stats}, ensure_ascii=False))",
    ])
    ec, out, err = exe.execute("python3 -c " + _q(script))
    if ec != 0:
        return {
            "passed": False,
            "path": path,
            "inspection": base.get("inspection", ""),
            "reason": f"dynamic driver quality check failed: {err or out}",
        }
    try:
        report = json.loads((out or "").strip())
    except json.JSONDecodeError:
        return {
            "passed": False,
            "path": path,
            "inspection": base.get("inspection", ""),
            "reason": f"dynamic driver quality check returned invalid JSON: {out!r}",
        }
    report["path"] = path
    report["inspection"] = base.get("inspection", "")
    return report


def _repair_remote_palm_dynamic_driver(exe, path: str) -> dict[str, Any]:
    """Clamp physically impossible negative water vapor values in-place."""
    if not path:
        return {"passed": False, "path": path, "changed": False, "reason": "empty path"}
    script = "\n".join([
        "import json",
        "import time",
        "import numpy as np",
        "from netCDF4 import Dataset",
        f"path = {path!r}",
        "report = {'path': path, 'changed': False, 'variables': {}}",
        "with Dataset(path, 'r+') as ds:",
        "    for name, var in ds.variables.items():",
        "        if 'qv' not in name.lower():",
        "            continue",
        "        var.set_auto_maskandscale(False)",
        "        values = np.asarray(var[:])",
        "        if not np.issubdtype(values.dtype, np.floating):",
        "            continue",
        "        fill = getattr(var, '_FillValue', None)",
        "        valid = np.isfinite(values)",
        "        if fill is not None:",
        "            try:",
        "                valid = valid & (values != fill)",
        "            except Exception:",
        "                pass",
        "        negative = valid & (values < 0.0)",
        "        count = int(negative.sum())",
        "        if count <= 0:",
        "            continue",
        "        before_min = float(np.min(values[negative]))",
        "        values[negative] = 0.0",
        "        var[:] = values",
        "        report['changed'] = True",
        "        report['variables'][name] = {'negative_count': count, 'min_before': before_min}",
        "    if report['changed']:",
        "        history = getattr(ds, 'history', '')",
        "        addition = time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime()) + ' WPAgent clamped negative water vapor values to 0 after WRF4PALM surface extrapolation.'",
        "        ds.history = (history + '\\n' + addition).strip() if history else addition",
        "print(json.dumps({'passed': True, **report}, ensure_ascii=False))",
    ])
    ec, out, err = exe.execute("python3 -c " + _q(script))
    if ec != 0:
        return {
            "passed": False,
            "path": path,
            "changed": False,
            "reason": err or out or "dynamic driver repair failed",
        }
    try:
        return json.loads((out or "").strip())
    except json.JSONDecodeError:
        return {
            "passed": False,
            "path": path,
            "changed": False,
            "reason": f"dynamic driver repair returned invalid JSON: {out!r}",
        }


def _verify_remote_palm_static_driver(
    exe,
    path: str,
    *,
    building_expected: bool = False,
) -> dict[str, Any]:
    """Verify that a PALM static driver contains usable surface fields."""
    base = _verify_remote_netcdf(exe, path)
    if not base["passed"]:
        return base
    script = "\n".join([
        "import json",
        "import numpy as np",
        "from netCDF4 import Dataset",
        f"path = {path!r}",
        f"building_expected = {bool(building_expected)!r}",
        "errors = []",
        "warnings = []",
        "stats = {}",
        "with Dataset(path) as ds:",
        "    names = set(ds.variables)",
        "    if 'zt' in names:",
        "        var = ds.variables['zt']",
        "        fill = getattr(var, '_FillValue', None)",
        "        var.set_auto_maskandscale(False)",
        "        values = np.asarray(var[:])",
        "        valid = np.isfinite(values) if np.issubdtype(values.dtype, np.floating) else np.ones(values.shape, dtype=bool)",
        "        if fill is not None:",
        "            try:",
        "                valid = valid & (values != fill)",
        "            except Exception:",
        "                pass",
        "        good = values[valid]",
        "        if good.size == 0:",
        "            errors.append('zt has no valid values')",
        "        else:",
        "            stats['zt'] = {'min': float(np.min(good)), 'max': float(np.max(good)), 'valid': int(good.size)}",
        "            if float(np.max(good) - np.min(good)) == 0.0:",
        "                warnings.append('zt is spatially constant')",
        "    else:",
        "        warnings.append('zt variable missing')",
        "    surface_names = {'surface_fraction', 'vegetation_type', 'pavement_type', 'water_type'}",
        "    if not (surface_names & names):",
        "        errors.append('static surface variables missing')",
        "    if 'surface_fraction' in names:",
        "        values = np.asarray(ds.variables['surface_fraction'][:])",
        "        finite = values[np.isfinite(values)] if np.issubdtype(values.dtype, np.floating) else values",
        "        total = float(np.sum(finite)) if finite.size else 0.0",
        "        stats['surface_fraction_sum'] = total",
        "        if total <= 0.0:",
        "            errors.append('surface_fraction is all zero or empty')",
        "        if values.ndim >= 3:",
        "            overlap = np.sum(values > 0, axis=0)",
        "            if int(np.max(overlap)) > 1:",
        "                errors.append('more than one surface type is assigned to at least one grid cell')",
        "    if 'pavement_type' in names:",
        "        pav = np.asarray(ds.variables['pavement_type'][:])",
        "        stats['pavement_type_values'] = sorted({int(v) for v in np.asarray(pav).ravel() if np.isfinite(v)})[:20]",
        "        if np.any(pav == 0) and 'pavement_pars' not in names:",
        "            errors.append('pavement_type contains 0 but static driver lacks pavement_pars')",
        "    soil_required = False",
        "    for surface_type_name in ('vegetation_type', 'pavement_type'):",
        "        if surface_type_name in names:",
        "            var = ds.variables[surface_type_name]",
        "            fill = getattr(var, '_FillValue', None)",
        "            var.set_auto_maskandscale(False)",
        "            values = np.asarray(var[:])",
        "            valid = np.isfinite(values) if np.issubdtype(values.dtype, np.floating) else np.ones(values.shape, dtype=bool)",
        "            if fill is not None:",
        "                valid = valid & (values != fill)",
        "            soil_required = soil_required or bool(np.any(valid))",
        "    if soil_required:",
        "        if 'soil_type' not in names:",
        "            errors.append('soil_type missing while vegetation_type or pavement_type is assigned')",
        "        else:",
        "            var = ds.variables['soil_type']",
        "            fill = getattr(var, '_FillValue', None)",
        "            var.set_auto_maskandscale(False)",
        "            values = np.asarray(var[:])",
        "            valid = np.isfinite(values) if np.issubdtype(values.dtype, np.floating) else np.ones(values.shape, dtype=bool)",
        "            if fill is not None:",
        "                valid = valid & (values != fill)",
        "            stats['soil_type_valid'] = int(np.sum(valid))",
        "            if not np.any(valid):",
        "                errors.append('soil_type has no valid values')",
        "    building_vars = sorted(name for name in names if name.startswith('building') or name.startswith('buildings'))",
        "    stats['building_variables'] = building_vars",
        "    if building_expected and not building_vars:",
        "        errors.append('building variables missing while buildings are enabled')",
        "print(json.dumps({'passed': not errors, 'errors': errors, 'warnings': warnings, 'stats': stats}, ensure_ascii=False))",
    ])
    ec, out, err = exe.execute("python3 -c " + _q(script))
    if ec != 0:
        return {
            "passed": False,
            "path": path,
            "inspection": base.get("inspection", ""),
            "reason": f"static driver quality check failed: {err or out}",
        }
    try:
        report = json.loads((out or "").strip())
    except json.JSONDecodeError:
        return {
            "passed": False,
            "path": path,
            "inspection": base.get("inspection", ""),
            "reason": f"static driver quality check returned invalid JSON: {out!r}",
        }
    report["path"] = path
    report["inspection"] = base.get("inspection", "")
    return report


def _repair_remote_palm_static_surface_fraction(
    exe,
    path: str,
) -> dict[str, Any]:
    """Fill PALM static surface fields when PALMPY mapped landuse to empty values."""
    script = "\n".join([
        "import json",
        "import numpy as np",
        "from netCDF4 import Dataset",
        f"path = {path!r}",
        "report = {'path': path, 'changed': False, 'warnings': []}",
        "with Dataset(path, 'r+') as ds:",
        "    names = set(ds.variables)",
        "    if 'surface_fraction' not in names:",
        "        raise RuntimeError('surface_fraction missing')",
        "    sf = ds.variables['surface_fraction']",
        "    sf.set_auto_maskandscale(False)",
        "    sf_values = np.asarray(sf[:])",
        "    if sf_values.ndim != 3 or sf_values.shape[0] < 2:",
        "        raise RuntimeError('surface_fraction must be at least 2 x y x x')",
        "    building_mask = None",
        "    for building_name in ('buildings_2d', 'building_type'):",
        "        if building_name in names:",
        "            var = ds.variables[building_name]",
        "            var.set_auto_maskandscale(False)",
        "            values = np.asarray(var[:])",
        "            fill = getattr(var, '_FillValue', None)",
        "            valid = np.isfinite(values) if np.issubdtype(values.dtype, np.floating) else np.ones(values.shape, dtype=bool)",
        "            if fill is not None:",
        "                valid = valid & (values != fill)",
        "            valid = valid & (values > 0)",
        "            building_mask = valid if building_mask is None else (building_mask | valid)",
        "    if building_mask is None:",
        "        building_mask = np.zeros(sf_values.shape[1:], dtype=bool)",
        "        report['warnings'].append('building mask missing; all cells assigned vegetation')",
        "    repaired = np.zeros(sf_values.shape, dtype=sf_values.dtype)",
        "    repaired[0, :, :] = 1.0",
        "    repaired[0, building_mask] = 0.0",
        "    repaired[1, building_mask] = 1.0",
        "    sf[:] = repaired",
        "    if 'vegetation_type' in names:",
        "        var = ds.variables['vegetation_type']",
        "        var.set_auto_maskandscale(False)",
        "        fill = getattr(var, '_FillValue', -127)",
        "        values = np.full(var.shape, fill, dtype=var.dtype)",
        "        values[~building_mask] = 3",
        "        var[:] = values",
        "    if 'pavement_type' in names:",
        "        var = ds.variables['pavement_type']",
        "        var.set_auto_maskandscale(False)",
        "        fill = getattr(var, '_FillValue', -127)",
        "        values = np.full(var.shape, fill, dtype=var.dtype)",
        "        values[building_mask] = 1",
        "        var[:] = values",
        "    if 'soil_type' in names:",
        "        var = ds.variables['soil_type']",
        "    else:",
        "        var = ds.createVariable('soil_type', 'i1', ('y', 'x'), fill_value=-127)",
        "    var.set_auto_maskandscale(False)",
        "    fill = getattr(var, '_FillValue', -127)",
        "    values = np.full(var.shape, fill, dtype=var.dtype)",
        "    values[:, :] = 3",
        "    var[:] = values",
        "    history = getattr(ds, 'history', '')",
        "    addition = 'WPAgent repaired empty surface_fraction after PALMPY landuse mapping failure.'",
        "    ds.history = (history + '\\n' + addition).strip() if history else addition",
        "    report.update({",
        "        'changed': True,",
        "        'building_cells': int(np.sum(building_mask)),",
        "        'surface_fraction_sum': float(np.sum(repaired)),",
        "    })",
        "print(json.dumps(report, ensure_ascii=False))",
    ])
    ec, out, err = exe.execute("python3 -c " + _q(script))
    if ec != 0:
        return {
            "passed": False,
            "path": path,
            "reason": err or out or "static driver repair failed",
        }
    try:
        return {"passed": True, **json.loads((out or "").strip())}
    except json.JSONDecodeError:
        return {
            "passed": False,
            "path": path,
            "reason": f"static driver repair returned invalid JSON: {out!r}",
        }


def _copy_remote_inputs(
    exe,
    source_paths: list[str],
    target_dir: str,
    *,
    file_pattern: str = "*",
) -> dict[str, Any]:
    """Copy recorded remote input files into a clean SoftwareRun directory."""
    exe.execute(f"mkdir -p {_q(target_dir)}")
    copied_sources: list[str] = []
    errors: list[str] = []
    for source in dict.fromkeys(path for path in source_paths if path):
        source_q = _q(source)
        target_q = _q(target_dir)
        command = (
            f"if test -f {source_q}; then cp {source_q} {target_q}/; "
            f"elif test -d {source_q}; then "
            f"find {source_q} -maxdepth 1 -type f -name {_q(file_pattern)} "
            f"-exec cp {{}} {target_q}/ \\;; "
            "else exit 2; fi"
        )
        ec, out, err = exe.execute(command)
        if ec == 0:
            copied_sources.append(source)
        else:
            errors.append(f"{source}: {err or out}")
    _, count_out, _ = exe.execute(
        f"find {_q(target_dir)} -maxdepth 1 -type f -name {_q(file_pattern)} "
        "2>/dev/null | wc -l"
    )
    file_count = int(count_out.strip()) if count_out.strip().isdigit() else 0
    return {
        "target_dir": target_dir,
        "file_count": file_count,
        "copied_sources": copied_sources,
        "errors": errors,
    }


def _stage_palm_driver_inputs(
    exe,
    source_paths_by_type: dict[str, list[str]],
    input_dir: str,
    run_id: str,
) -> dict[str, Any]:
    """Stage one static and one dynamic driver using PALM canonical names."""
    expected_types = {
        "palm_static_driver": "static",
        "palm_dynamic_driver": "dynamic",
    }
    staged_files: dict[str, str] = {}
    errors: list[str] = []

    for artifact_type, suffix in expected_types.items():
        paths = list(
            dict.fromkeys(
                path
                for path in source_paths_by_type.get(artifact_type, [])
                if path
            )
        )
        if len(paths) != 1:
            errors.append(
                f"{artifact_type} 必须绑定且只能绑定一个远程文件，实际为 {len(paths)}"
            )
            continue
        source = paths[0]
        target = f"{input_dir.rstrip('/')}/{run_id}_{suffix}"
        ec, out, err = exe.execute(
            f"test -s {_q(source)} && cp {_q(source)} {_q(target)}"
        )
        if ec != 0:
            errors.append(f"{artifact_type} 暂存失败: {err or out or source}")
            continue
        if artifact_type == "palm_dynamic_driver":
            verification = _verify_remote_palm_dynamic_driver(exe, target)
        else:
            verification = _verify_remote_palm_static_driver(exe, target)
        if not verification["passed"]:
            errors.append(
                f"{artifact_type} 未通过输入验收: "
                f"{verification.get('reason') or verification.get('errors') or verification.get('inspection', '')}"
            )
            continue
        staged_files[artifact_type] = target

    return {
        "passed": not errors and set(staged_files) == set(expected_types),
        "input_dir": input_dir,
        "files": staged_files,
        "errors": errors,
    }


def _verify_wrf4palm_time_contract(
    exe,
    config_path: Path,
    remote_input_dir: str,
) -> dict[str, Any]:
    """Ensure staged WRF timestamps exactly cover WRF4PALM interpolation times."""
    import ast
    from datetime import datetime, timedelta

    parser = configparser.RawConfigParser()
    try:
        parser.read(config_path, encoding="utf-8")

        def _one(section: str, name: str):
            return ast.literal_eval(parser.get(section, name))[0]

        start = datetime(
            int(_one("wrf", "start_year")),
            int(_one("wrf", "start_month")),
            int(_one("wrf", "start_day")),
            int(_one("wrf", "start_hour")),
        )
        end = datetime(
            int(_one("wrf", "end_year")),
            int(_one("wrf", "end_month")),
            int(_one("wrf", "end_day")),
            int(_one("wrf", "end_hour")),
        )
        interval = float(_one("wrf", "dynamic_ts"))
        if end < start or interval <= 0:
            raise ValueError("起止时刻或 dynamic_ts 无效")
    except Exception as exc:
        return {
            "passed": False,
            "errors": [f"WRF4PALM 时间配置无法解析: {exc}"],
        }

    expected: list[str] = []
    current = start
    while current <= end:
        expected.append(current.strftime("%Y-%m-%d_%H:%M:%S"))
        current += timedelta(seconds=interval)
    if expected[-1] != end.strftime("%Y-%m-%d_%H:%M:%S"):
        expected.append(end.strftime("%Y-%m-%d_%H:%M:%S"))

    script = "\n".join([
        "import glob, json",
        "from netCDF4 import Dataset, chartostring",
        f"files = sorted(glob.glob({f'{remote_input_dir.rstrip('/')}/wrfout*'!r}))",
        "times = []",
        "errors = []",
        "for path in files:",
        "    try:",
        "        with Dataset(path) as ds:",
        "            if 'Times' not in ds.variables:",
        "                errors.append(path + ': Times missing')",
        "                continue",
        "            values = chartostring(ds.variables['Times'][:])",
        "            times.extend(str(value).strip() for value in values)",
        "    except Exception as exc:",
        "        errors.append(path + ': ' + str(exc))",
        "print(json.dumps({'files': files, 'times': sorted(set(times)), 'errors': errors}))",
    ])
    ec, out, err = exe.execute("python3 -c " + _q(script))
    if ec != 0:
        return {
            "passed": False,
            "expected_times": expected,
            "errors": [f"WRF 时间检查程序失败: {err or out}"],
        }
    try:
        inspection = json.loads((out or "").strip())
    except json.JSONDecodeError:
        return {
            "passed": False,
            "expected_times": expected,
            "errors": [f"WRF 时间检查返回无效结果: {out!r}"],
        }
    available = set(inspection.get("times") or [])
    missing = [timestamp for timestamp in expected if timestamp not in available]
    errors = list(inspection.get("errors") or [])
    if missing:
        errors.append("缺少 WRF 时次: " + ", ".join(missing[:20]))
    return {
        "passed": not errors,
        "expected_times": expected,
        "available_start": min(available) if available else "",
        "available_end": max(available) if available else "",
        "missing_times": missing,
        "source_file_count": len(inspection.get("files") or []),
        "errors": errors,
    }


def _stage_palm_auxiliary_inputs(
    exe,
    namelist_path: Path,
    env: dict[str, Any],
    input_dir: str,
    run_id: str,
) -> dict[str, Any]:
    """Stage deterministic auxiliary files required by the chosen namelist."""
    import re

    content = namelist_path.read_text(encoding="utf-8", errors="replace")
    match = re.search(
        r"(?mi)^\s*radiation_scheme\s*=\s*['\"]([^'\"]+)['\"]",
        content,
    )
    radiation_scheme = match.group(1).strip().lower() if match else ""
    required_sources: dict[str, str] = {}
    if radiation_scheme == "rrtmg":
        required_sources = {
            "rrtmg_lw": env["rrtmg_lw_path"],
            "rrtmg_sw": env["rrtmg_sw_path"],
        }

    staged_files: dict[str, str] = {}
    errors: list[str] = []
    for input_name, source in required_sources.items():
        suffix = "rlw" if input_name == "rrtmg_lw" else "rsw"
        target = f"{input_dir.rstrip('/')}/{run_id}_{suffix}"
        ec, out, err = exe.execute(
            f"test -s {_q(source)} && cp {_q(source)} {_q(target)}"
        )
        if ec != 0:
            errors.append(
                f"{input_name} 缺失或复制失败: {err or out or source}"
            )
        else:
            staged_files[input_name] = target

    return {
        "passed": not errors,
        "radiation_scheme": radiation_scheme,
        "files": staged_files,
        "errors": errors,
    }


def _read_palm_namelist_contract(namelist_path: Path) -> dict[str, Any]:
    """Read the small deterministic contract needed for driver validation."""
    try:
        import f90nml

        parsed = f90nml.read(str(namelist_path))
    except Exception as exc:
        raise ValueError(f"PALM namelist 无法解析: {exc}") from exc

    initialization = dict(parsed.get("initialization_parameters") or {})
    runtime = dict(parsed.get("runtime_parameters") or {})
    required = ("nx", "ny", "nz", "dx", "dy", "dz")
    missing = [key for key in required if initialization.get(key) is None]
    if runtime.get("end_time") is None:
        missing.append("end_time")
    if missing:
        raise ValueError("PALM namelist 缺少契约参数: " + ", ".join(missing))
    return {
        "nx": int(initialization["nx"]),
        "ny": int(initialization["ny"]),
        "nz": int(initialization["nz"]),
        "dx": float(initialization["dx"]),
        "dy": float(initialization["dy"]),
        "dz": float(initialization["dz"]),
        "psolver": str(initialization.get("psolver") or "").strip().lower(),
        "end_time": float(runtime["end_time"]),
    }


def _verify_palm_parallel_contract(
    namelist_path: Path,
    mpi_ranks: int,
    npex: int = 0,
    npey: int = 0,
) -> dict[str, Any]:
    """Check PALM solver/grid constraints that are known before submission."""
    try:
        expected = _read_palm_namelist_contract(namelist_path)
    except ValueError as exc:
        return {"passed": False, "errors": [str(exc)], "warnings": []}
    errors: list[str] = []
    warnings: list[str] = []
    nx_points = expected["nx"] + 1
    ny_points = expected["ny"] + 1
    psolver = expected.get("psolver", "")
    if psolver == "poisfft" and nx_points % 2 != 0:
        errors.append(
            f"psolver=poisfft requires nx+1 to be even, got nx+1={nx_points}"
        )
    if psolver == "multigrid" and mpi_ranks > 1:
        eff_npex = npex if npex > 0 else mpi_ranks
        eff_npey = npey if npey > 0 else 1
        if nx_points % eff_npex != 0 or ny_points % eff_npey != 0:
            errors.append(
                "psolver=multigrid 处理器分解不整除: "
                f"nx+1={nx_points} npex={eff_npex}, "
                f"ny+1={ny_points} npey={eff_npey}"
            )
    if not psolver:
        warnings.append("psolver is not set explicitly in PALM namelist")
    return {
        "passed": not errors,
        "expected": expected,
        "mpi_ranks": mpi_ranks,
        "npex": npex,
        "npey": npey,
        "errors": errors,
        "warnings": warnings,
    }


def _verify_palm_input_contract(
    exe,
    namelist_path: Path,
    static_path: str,
    dynamic_path: str,
) -> dict[str, Any]:
    """Verify grid dimensions, spacing, time coverage, and core driver fields."""
    try:
        expected = _read_palm_namelist_contract(namelist_path)
    except ValueError as exc:
        return {"passed": False, "errors": [str(exc)], "warnings": []}

    script = "\n".join([
        "import json",
        "import numpy as np",
        "from netCDF4 import Dataset",
        f"expected = {expected!r}",
        f"static_path = {static_path!r}",
        f"dynamic_path = {dynamic_path!r}",
        "errors = []",
        "warnings = []",
        "def spacing(ds, name):",
        "    values = ds.variables[name][:]",
        "    return float(values[1] - values[0]) if len(values) > 1 else None",
        "with Dataset(static_path) as static:",
        "    dims = {k: len(v) for k, v in static.dimensions.items()}",
        "    if dims.get('x') != expected['nx'] + 1: errors.append(f\"static x={dims.get('x')} expected={expected['nx'] + 1}\")",
        "    if dims.get('y') != expected['ny'] + 1: errors.append(f\"static y={dims.get('y')} expected={expected['ny'] + 1}\")",
        "    if 'x' in static.variables and abs(spacing(static, 'x') - expected['dx']) > 1e-6: errors.append('static dx mismatch')",
        "    if 'y' in static.variables and abs(spacing(static, 'y') - expected['dy']) > 1e-6: errors.append('static dy mismatch')",
        "    if not ({'surface_fraction', 'vegetation_type', 'pavement_type', 'buildings_2d'} & set(static.variables)): errors.append('static surface variables missing')",
        "    if 'pavement_type' in static.variables:",
        "        pav = np.asarray(static.variables['pavement_type'][:])",
        "        if np.any(pav == 0) and 'pavement_pars' not in static.variables:",
        "            errors.append('pavement_type contains 0 but static driver lacks pavement_pars')",
        "    soil_required = False",
        "    for surface_type_name in ('vegetation_type', 'pavement_type'):",
        "        if surface_type_name in static.variables:",
        "            var = static.variables[surface_type_name]",
        "            fill = getattr(var, '_FillValue', None)",
        "            var.set_auto_maskandscale(False)",
        "            values = np.asarray(var[:])",
        "            valid = np.isfinite(values) if np.issubdtype(values.dtype, np.floating) else np.ones(values.shape, dtype=bool)",
        "            if fill is not None:",
        "                valid = valid & (values != fill)",
        "            soil_required = soil_required or bool(np.any(valid))",
        "    if soil_required and 'soil_type' not in static.variables:",
        "        errors.append('soil_type missing while vegetation_type or pavement_type is assigned')",
        "    if soil_required and 'soil_type' in static.variables:",
        "        var = static.variables['soil_type']",
        "        fill = getattr(var, '_FillValue', None)",
        "        var.set_auto_maskandscale(False)",
        "        values = np.asarray(var[:])",
        "        valid = np.isfinite(values) if np.issubdtype(values.dtype, np.floating) else np.ones(values.shape, dtype=bool)",
        "        if fill is not None:",
        "            valid = valid & (values != fill)",
        "        if not np.any(valid): errors.append('soil_type has no valid values')",
        "with Dataset(dynamic_path) as dynamic:",
        "    dims = {k: len(v) for k, v in dynamic.dimensions.items()}",
        "    if dims.get('x') != expected['nx'] + 1: errors.append(f\"dynamic x={dims.get('x')} expected={expected['nx'] + 1}\")",
        "    if dims.get('y') != expected['ny'] + 1: errors.append(f\"dynamic y={dims.get('y')} expected={expected['ny'] + 1}\")",
        "    if dims.get('z') != expected['nz']: errors.append(f\"dynamic z={dims.get('z')} expected={expected['nz']}\")",
        "    if 'x' in dynamic.variables and abs(spacing(dynamic, 'x') - expected['dx']) > 1e-6: errors.append('dynamic dx mismatch')",
        "    if 'y' in dynamic.variables and abs(spacing(dynamic, 'y') - expected['dy']) > 1e-6: errors.append('dynamic dy mismatch')",
        "    required_vars = {'init_atmosphere_u', 'init_atmosphere_v', 'init_atmosphere_w', 'init_atmosphere_pt', 'init_atmosphere_qv'}",
        "    missing_vars = sorted(required_vars - set(dynamic.variables))",
        "    if missing_vars: errors.append('dynamic variables missing: ' + ', '.join(missing_vars))",
        "    for name in sorted(required_vars - set(missing_vars)):",
        "        var = dynamic.variables[name]",
        "        fill = getattr(var, '_FillValue', None)",
        "        var.set_auto_maskandscale(False)",
        "        values = np.asarray(var[:])",
        "        total = int(values.size)",
        "        valid = np.isfinite(values) if np.issubdtype(values.dtype, np.floating) else np.ones(values.shape, dtype=bool)",
        "        if fill is not None:",
        "            try:",
        "                valid = valid & (values != fill)",
        "            except Exception:",
        "                pass",
        "        valid_count = int(valid.sum())",
        "        if total == 0 or valid_count == 0: errors.append(name + ' has no valid non-fill values')",
        "        elif valid_count / total < 0.8: warnings.append(name + f' valid_fraction={valid_count / total:.3f}')",
        "        good = values[valid]",
        "        if good.size and name in {'init_atmosphere_u', 'init_atmosphere_v'} and float(np.nanmax(np.abs(good))) > 80.0:",
        "            errors.append(name + ' outside plausible wind range +/-80 m/s')",
        "        if good.size and name == 'init_atmosphere_w' and float(np.nanmax(np.abs(good))) > 20.0:",
        "            errors.append(name + ' outside plausible vertical wind range +/-20 m/s')",
        "        if good.size and name == 'init_atmosphere_pt' and (float(np.nanmin(good)) < 150.0 or float(np.nanmax(good)) > 380.0):",
        "            errors.append(name + ' outside plausible potential temperature range 150-380 K')",
        "        if good.size and name == 'init_atmosphere_qv' and (float(np.nanmin(good)) < 0.0 or float(np.nanmax(good)) > 0.08):",
        "            errors.append(name + ' outside plausible water vapor range 0-0.08 kg/kg')",
        "    if 'time' not in dynamic.variables: errors.append('dynamic time missing')",
        "    else:",
        "        times = dynamic.variables['time'][:]",
        "        if len(times) == 0: errors.append('dynamic time is empty')",
        "        elif float(times[0]) > 0.0 or float(times[-1]) < expected['end_time']: errors.append(f\"dynamic time coverage={float(times[0])}..{float(times[-1])} expected=0..{expected['end_time']}\")",
        "print(json.dumps({'passed': not errors, 'expected': expected, 'errors': errors, 'warnings': warnings}))",
    ])
    ec, out, err = exe.execute("python3 -c " + _q(script))
    if ec != 0:
        return {
            "passed": False,
            "expected": expected,
            "errors": [f"驱动契约检查程序失败: {err or out}"],
            "warnings": [],
        }
    try:
        report = json.loads((out or "").strip())
    except json.JSONDecodeError:
        return {
            "passed": False,
            "expected": expected,
            "errors": [f"驱动契约检查返回无效结果: {out!r}"],
            "warnings": [],
        }
    return report


def _file_exists(exe, path: str) -> bool:
    ec, out, _ = exe.execute(
        f"test -f {_q(path)} && echo OK || echo MISSING"
    )
    return "OK" in out


def _parse_palm_model_seconds(progress_line: str) -> float | None:
    """Parse PALM model time from either labeled or RUN_CONTROL table lines."""
    import re

    labeled = re.search(r"[Tt]ime:\s*([0-9.]+)", progress_line)
    if labeled:
        return float(labeled.group(1))
    clock = re.search(
        r"\b(\d{3,}):([0-5]\d):([0-5]\d(?:\.\d+)?)\b",
        progress_line,
    )
    if not clock:
        return None
    return (
        int(clock.group(1)) * 3600
        + int(clock.group(2)) * 60
        + float(clock.group(3))
    )


def _parse_palm_left_percent(progress_line: str) -> float | None:
    """Parse PALM text progress like '[XXXX____]  84.0 left'."""
    import re

    match = re.search(r"\b([0-9]+(?:\.[0-9]+)?)\s+left\b", progress_line)
    if not match:
        return None
    left = float(match.group(1))
    if 0.0 <= left <= 100.0:
        return round(100.0 - left, 1)
    return None


def _poll_palm(
    exe,
    palm_run_dir: str,
    *,
    process_id: str,
    run_id: str,
    timeout: int = 7200,
    interval: int = 30,
):
    """轮询等待 palmrun 结束，并按 RUN_CONTROL 模式时间显示进度。

    会尝试从 palm_p3d 读取 end_time 计算进度百分比。
    发射事件: palm_progress {percent, progress_line, current_time?, elapsed?, eta?}
    """
    deadline = time.time() + timeout
    dead_count = 0
    poll_start = time.time()
    last_log_percent = -100.0
    last_log_at = 0.0
    last_seen_percent = 0.0
    _software_progress_log("PALM", 0.0, status="monitoring")

    # 读取 end_time 用于百分比计算
    total_seconds = 0
    _, end_out, _ = exe.execute(
        f"grep -i 'end_time' "
        f"{_q(f'{palm_run_dir}/INPUT/{run_id}_p3d')} 2>/dev/null | head -1 "
        "| sed 's/.*=[[:space:]]*\\([0-9.]*\\).*/\\1/'"
    )
    try:
        total_seconds = float(end_out.strip()) if end_out.strip() else 0
    except ValueError:
        total_seconds = 0

    while time.time() < deadline:
        _, count_out, _ = exe.execute(
            f"find {_q(f'{palm_run_dir}/OUTPUT')} -name '*.nc' "
            "-type f -size +0c 2>/dev/null | wc -l"
        )
        count = int(count_out.strip()) if count_out.strip().isdigit() else 0

        _, proc_out, _ = exe.execute(
            f"kill -0 {_q(process_id)} 2>/dev/null && echo running || echo 'not running'"
        )
        if "not running" in proc_out:
            dead_count += 1
            if dead_count >= 2:
                _, crash_out, _ = exe.execute(
                    f"grep -E -i '\\+\\+\\+ palmrun crashed|fatal error|"
                    f"mpi_abort|segmentation fault|floating point exception|"
                    f"terminated abnormally' "
                    f"{_q(f'{palm_run_dir}/MONITORING')}/* "
                    "2>/dev/null | tail -20"
                )
                if (crash_out or "").strip():
                    _emit_event(
                        "palm_progress",
                        {"percent": -1, "error": "crash signature"},
                    )
                    _software_progress_log(
                        "PALM",
                        last_seen_percent,
                        status="failed",
                        error=(crash_out or "").strip()[-500:],
                    )
                    return -1
                if count > 0:
                    _emit_event("palm_progress", {"percent": 100, "done": True})
                    _software_progress_log(
                        "PALM", 100.0, status="done", outputs=count
                    )
                    return count
                _emit_event("palm_progress", {"percent": -1, "error": "process dead"})
                _software_progress_log("PALM", last_seen_percent, status="failed", error="process dead")
                return -1
        else:
            dead_count = 0
            _, runctl, _ = exe.execute(
                f"find {_q(f'{palm_run_dir}/MONITORING')} -maxdepth 1 "
                f"-type f -name {_q(f'{run_id}_rc*')} -exec tail -1 {{}} \\; "
                "2>/dev/null | tail -1"
            )
            if not runctl.strip():
                _, runctl, _ = exe.execute(
                    f"tail -c 20000 {_q(f'{palm_run_dir}/MONITORING/wpagent_palmrun.log')} "
                    "2>/dev/null | tr '\\r' '\\n' | "
                    "grep -E 'left|[Tt]ime:|[Pp]rogress:' | tail -1"
                )
            if runctl.strip():
                percent = 0.0
                import re as _re
                current_sec = _parse_palm_model_seconds(runctl)
                if current_sec is not None and total_seconds > 0:
                    percent = round(current_sec / total_seconds * 100, 1)
                elif _parse_palm_left_percent(runctl) is not None:
                    percent = _parse_palm_left_percent(runctl) or 0.0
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
                last_seen_percent = percent
                now = time.time()
                if percent - last_log_percent >= 5.0 or now - last_log_at >= 60.0:
                    _software_progress_log(
                        "PALM",
                        percent,
                        elapsed=elapsed,
                        eta=int(evt.get("eta", 0) or 0),
                        status="running",
                    )
                    last_log_percent = percent
                    last_log_at = now

        time.sleep(interval)

    _software_progress_log("PALM", last_seen_percent, status="timeout")
    return 0
