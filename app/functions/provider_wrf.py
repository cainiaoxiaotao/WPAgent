"""provider_wrf — WPS + WRF standalone function.

V2: All paths from remote_servers.local.json (wrf_environment section).
    MPI ranks computed from grid size, not hardcoded.
"""

from __future__ import annotations

import json
import re
import shlex
import tempfile
import time
from datetime import datetime, timedelta
from math import cos, radians
from pathlib import Path
from typing import Any

from agent.events import emit as _emit_event
from agent.output import info
from app.core.errors import ErrorCodes, ServiceError
from app.core.result import ServiceResult


_V4_ROOT = Path(__file__).resolve().parents[2]
"""WPAgent V4 根目录，用于创建项目内的短路径临时工作区。"""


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
    sim_time: str = "",
    elapsed: int = 0,
    eta: int = 0,
    status: str = "",
    outputs: int | None = None,
    expected_outputs: int | None = None,
    error: str = "",
) -> None:
    parts = [
        f"[SOFTWARE] name={name} action=run",
        f"[{_progress_bar(percent)}]",
        f"{min(100.0, max(0.0, float(percent or 0.0))):.1f}%",
    ]
    if status:
        parts.append(f"status={status}")
    if sim_time:
        parts.append(f"sim_time={sim_time}")
    if elapsed:
        parts.append(f"elapsed={_format_duration(elapsed)}")
    if eta:
        parts.append(f"eta={_format_duration(eta)}")
        estimated_finish = datetime.now().astimezone() + timedelta(seconds=eta)
        parts.append(f"estimated_finish={estimated_finish.strftime('%Y-%m-%d_%H:%M:%S')}")
    if outputs is not None:
        parts.append(f"outputs={outputs}")
    if expected_outputs is not None:
        parts.append(f"expected_outputs={expected_outputs}")
    if error:
        parts.append(f"error={json.dumps(error, ensure_ascii=False)}")
    info(" ".join(parts))


def provider_wrf(
    case_id: str,
    mode: str = "reuse",
    config_dir: str = "",
    software_run_id: str = "",
    source_wps_software_run_id: str = "",
    domain_requirement: dict[str, Any] | None = None,
) -> ServiceResult:
    """Execute WPS + WRF. Returns artifact details or failure.

    WPS and WRF are executed in an isolated remote directory:
    wrf_run_dir/runs/{software_run_id}/{wps,wrf}.

    If config_dir is set and mode='real', namelist files from config_dir
    are uploaded to the remote WRF run directory before execution.
    """
    if mode == "mock":
        return _mock(case_id)

    try:
        exe, srv = _connect()
    except Exception as e:
        return ServiceResult.failed(ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message=f"SSH failed: {e}", recoverable=True))

    try:
        env = _get_env(srv)
        wps_dir = env["wps_dir"]
        wrf_run_base = env["wrf_run_dir"]
        ref_dir = env["reference_wrf_dir"]

        phases: dict = {}

        source_wps_run_id = source_wps_software_run_id.strip()
        run_wps = mode in {"real", "wps_only"} and not source_wps_run_id
        run_wrf = mode == "real"
        run_id = software_run_id.strip()
        if not run_id and mode in {"real", "wps_only", "reuse"}:
            return ServiceResult.failed(
                ServiceError(
                    code=ErrorCodes.PROVIDER_RUN_FAILED,
                    message="software_run_id is required for remote WRF run isolation",
                    recoverable=False,
                ),
                data={"stage": "run_identity", "missing_files": [], "validation_status": "failed"},
            )
        if run_id and not re.fullmatch(r"[A-Za-z0-9_.-]+", run_id):
            return ServiceResult.failed(
                ServiceError(
                    code=ErrorCodes.PROVIDER_RUN_FAILED,
                    message=f"invalid software_run_id for remote path: {run_id}",
                    recoverable=False,
                ),
                data={"stage": "run_identity", "missing_files": [], "validation_status": "failed"},
            )

        remote_run_root = f"{wrf_run_base}/runs/{run_id}"
        wrf_run = f"{remote_run_root}/wrf"
        wps_run = (
            f"{wrf_run_base}/runs/{source_wps_run_id}/wps"
            if source_wps_run_id
            else f"{remote_run_root}/wps"
        )
        wps_archive_dir = wps_run
        if source_wps_run_id:
            if mode != "real" or source_wps_run_id == run_id:
                return ServiceResult.failed(
                    ServiceError(
                        code=ErrorCodes.PROVIDER_RUN_FAILED,
                        message="source_wps_software_run_id must reference a different WPS-only run",
                        recoverable=False,
                    )
                )
            source_ec, _, _ = exe.execute(f"test -d {wps_run}")
            if source_ec != 0:
                return ServiceResult.failed(
                    ServiceError(
                        code=ErrorCodes.PROVIDER_RUN_FAILED,
                        message=f"source WPS workspace does not exist: {wps_run}",
                        recoverable=False,
                    )
                )

        if run_wps:
            exe.execute(f"rm -rf {remote_run_root} && mkdir -p {wrf_run} {wps_run}")
            _prepare_remote_wps_workspace(exe, wps_dir, wps_run)
        elif mode == "real" and source_wps_run_id:
            exe.execute(f"rm -rf {remote_run_root} && mkdir -p {wrf_run}")

        # WPS must use the namelist generated for this trial, not a stale remote file.
        if run_wps and config_dir:
            local_wps_namelist = Path(config_dir) / "namelist.wps"
            if local_wps_namelist.exists():
                if not exe.upload_file(local_wps_namelist, f"{wps_run}/namelist.wps"):
                    return ServiceResult.failed(
                        ServiceError(
                            code=ErrorCodes.PROVIDER_RUN_FAILED,
                            message="failed to upload namelist.wps before WPS",
                            recoverable=False,
                        ),
                        data=_provider_diagnostics(
                            "wps_upload",
                            phases,
                            wps_run,
                            wrf_run,
                            remote_run_root,
                            wps_archive_dir,
                            config_dir,
                            "failed to upload namelist.wps before WPS",
                        ),
                    )

        # ── WPS ──
        submitted_wps = False
        if run_wps:
            exe.execute(f"rm -f {wps_run}/met_em.d0* {wps_run}/GRIBFILE.* {wps_run}/FILE:* 2>/dev/null; true")
            # 只在本次 WPS 工作目录建立 GRIB 链接，避免共享 /tmp 和共享 WPS 目录。
            era5_dir = env.get("era5_dir", "/home/user/Build_WRF/data/ERA5")
            exe.execute(f"cd {wps_run} && ./link_grib.csh {era5_dir}/*.grib")
            # 设置 VTable（指向与数据源匹配的变量表）
            vtable = env.get("vtable", f"{wps_dir}/ungrib/Variable_Tables/Vtable.ERA-interim.pl")
            exe.execute(f"cd {wps_run} && ln -sf {vtable} Vtable 2>/dev/null; true")
            # Run each WPS binary separately with output capture
            for step, cmd in [("geogrid", "./geogrid.exe"), ("ungrib", "./ungrib.exe"), ("metgrid", "./metgrid.exe")]:
                ec, out, err = exe.execute(f"cd {wps_run} && {cmd} 2>&1", timeout=3600)
                phases[step] = {
                    "ec": ec,
                    "stdout_tail": out[-3000:] if out else "",
                    "stderr_tail": err[-3000:] if err else "",
                }
                if ec != 0:
                    tail = out[-2000:] if out else ""
                    err = ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message=f"WPS {step} failed", recoverable=False, log_tail=[tail])
                    return ServiceResult.failed(
                        error=err,
                        data=_provider_diagnostics(
                            step,
                            phases,
                            wps_run,
                            wrf_run,
                            remote_run_root,
                            wps_archive_dir,
                            config_dir,
                            f"WPS {step} failed",
                        ),
                    )
                if step == "geogrid" and domain_requirement:
                    geometry_gate = _validate_geo_em_domain_gate(
                        exe,
                        wps_run,
                        domain_requirement,
                    )
                    phases["geo_em_domain_gate"] = geometry_gate
                    if geometry_gate.get("status") == "failed":
                        message = geometry_gate.get(
                            "error",
                            "geo_em domain geometry gate failed",
                        )
                        return ServiceResult.failed(
                            ServiceError(
                                code=ErrorCodes.PROVIDER_RUN_FAILED,
                                message=message,
                                recoverable=False,
                            ),
                            data=_provider_diagnostics(
                                "geo_em_domain_gate",
                                phases,
                                wps_run,
                                wrf_run,
                                remote_run_root,
                                wps_archive_dir,
                                config_dir,
                                message,
                                {"domain_geometry": geometry_gate},
                            ),
                        )
            submitted_wps = True

        # 复用 WPS-only 产物时也重新核对真实 geo_em，防止旧运行绕过新门禁。
        if domain_requirement and not run_wps:
            geometry_gate = _validate_geo_em_domain_gate(
                exe,
                wps_run,
                domain_requirement,
            )
            phases["geo_em_domain_gate"] = geometry_gate
            if geometry_gate.get("status") == "failed":
                message = geometry_gate.get(
                    "error",
                    "geo_em domain geometry gate failed",
                )
                return ServiceResult.failed(
                    ServiceError(
                        code=ErrorCodes.PROVIDER_RUN_FAILED,
                        message=message,
                        recoverable=False,
                    ),
                    data=_provider_diagnostics(
                        "geo_em_domain_gate",
                        phases,
                        wps_run,
                        wrf_run,
                        remote_run_root,
                        wps_archive_dir,
                        config_dir,
                        message,
                        {"domain_geometry": geometry_gate},
                    ),
                )

        met_em_count = _count_files(exe, f"{wps_run}/met_em.d0*")
        if met_em_count == 0:
            return ServiceResult.failed(
                ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message="WPS: no met_em files", recoverable=False),
                data=_provider_diagnostics(
                    "metgrid",
                    phases,
                    wps_run,
                    wrf_run,
                    remote_run_root,
                    wps_archive_dir,
                    config_dir,
                    "WPS: no met_em files",
                    {"met_em_count": met_em_count},
                ),
            )

        # metgrid 产物是 real.exe 的直接输入；在进入 FDDA 和 real.exe 前，
        # 必须确认它与本次 ConfigVersion 的 namelist.input 相容。
        local_wrf_namelist = Path(config_dir) / "namelist.input" if config_dir else None
        if run_wrf and local_wrf_namelist and local_wrf_namelist.exists():
            met_em_gate = _validate_met_em_gate(exe, wps_run, Path(config_dir))
            phases["met_em_gate"] = met_em_gate
            if met_em_gate.get("status") == "failed":
                message = met_em_gate.get("error", "met_em data gate failed")
                return ServiceResult.failed(
                    ServiceError(
                        code=ErrorCodes.PROVIDER_RUN_FAILED,
                        message=f"met_em data gate failed: {message}",
                        recoverable=False,
                    ),
                    data=_provider_diagnostics(
                        "met_em_gate",
                        phases,
                        wps_run,
                        wrf_run,
                        remote_run_root,
                        wps_archive_dir,
                        config_dir,
                        f"met_em data gate failed: {message}",
                        {"met_em_gate": met_em_gate},
                    ),
                )

        met_em_metadata = _collect_met_em_metadata(exe, wps_run)

        # OBS_DOMAIN depends on the met_em files produced for this exact run.
        if run_wrf and local_wrf_namelist and local_wrf_namelist.exists():
            prep_result = _prepare_fdda_inputs(exe, wps_run, Path(config_dir))
            phases["fdda_prepare"] = prep_result
            if prep_result.get("status") == "failed":
                return ServiceResult.failed(
                    ServiceError(
                        code=ErrorCodes.PROVIDER_RUN_FAILED,
                        message=f"FDDA preparation failed: {prep_result.get('error', 'unknown error')}",
                        recoverable=False,
                    ),
                    data=_provider_diagnostics(
                        "fdda_prepare",
                        phases,
                        wps_run,
                        wrf_run,
                        remote_run_root,
                        wps_archive_dir,
                        config_dir,
                        f"FDDA preparation failed: {prep_result.get('error', 'unknown error')}",
                    ),
                )

        if mode == "wps_only":
            return ServiceResult.succeeded(
                message=f"WPS: completed ({met_em_count} met_em files)",
                data={
                    "stage": "wps",
                    "phases": phases,
                    "wps": {
                        "submitted": submitted_wps,
                        "met_em_count": met_em_count,
                        "wps_dir": wps_run,
                        "wps_archive_dir": wps_archive_dir,
                        "met_em_metadata": met_em_metadata,
                    },
                    "wrf": {
                        "submitted": False,
                        "wrf_run_dir": wrf_run,
                        "remote_run_dir": remote_run_root,
                        "wrfout_count": 0,
                        "wrfout_domains": [],
                    },
                    "diagnostics": _provider_diagnostics(
                        "wps",
                        phases,
                        wps_run,
                        wrf_run,
                        remote_run_root,
                        wps_archive_dir,
                        config_dir,
                        f"WPS: completed ({met_em_count} met_em files)",
                        {
                            "met_em_count": met_em_count,
                            "met_em_metadata": met_em_metadata,
                        },
                    ),
                    "artifacts": [f"art_wps_output_{case_id}"],
                },
                artifacts=[f"art_wps_output_{case_id}"],
            )

        # ── WRF env init ──
        mpi_layout: dict[str, Any] = {"status": "skipped", "mpi_ranks": 0}
        if run_wrf:
            if config_dir:
                mpi_layout = _prepare_wrf_mpi_layout(Path(config_dir) / "namelist.input")
                phases["mpi_layout"] = mpi_layout
                if mpi_layout.get("status") == "failed":
                    message = mpi_layout.get("error", "failed to prepare WRF MPI layout")
                    return ServiceResult.failed(
                        ServiceError(
                            code=ErrorCodes.PROVIDER_RUN_FAILED,
                            message=message,
                            recoverable=False,
                        ),
                        data=_provider_diagnostics(
                            "mpi_layout",
                            phases,
                            wps_run,
                            wrf_run,
                            remote_run_root,
                            wps_archive_dir,
                            config_dir,
                            message,
                        ),
                    )

            # Upload generated namelist files to remote
            if config_dir:
                from pathlib import Path as _Path
                for fname in ["namelist.input", "namelist.wps"]:
                    local_file = _Path(config_dir) / fname
                    if local_file.exists():
                        exe.upload_file(local_file, f"{wrf_run}/{fname}")
                # Upload OBS_DOMAIN files (FDDA 观测数据) 到远程 WRF 运行目录
                for obs_f in sorted(_Path(config_dir).glob("OBS_DOMAIN*")):
                    exe.upload_file(obs_f, f"{wrf_run}/{obs_f.name}")
                    print(f"[provider_wrf] OBS_DOMAIN 已上传: {obs_f.name}")

            # Link WRF static runtime dependencies from the reference WRF/run
            # directory. This handles tables and physics data generically instead
            # of carrying one-off fixes for individual missing files.
            runtime_deps = _stage_wrf_runtime_dependencies(
                exe,
                ref_dir,
                wrf_run,
                Path(config_dir) / "namelist.input" if config_dir else None,
                env,
            )
            phases["runtime_dependencies"] = runtime_deps

        # ── WRF ──
        wpat = f"{wrf_run}/wrfout_d0*"
        submitted_wrf = False
        mpi = 0

        if run_wrf:
            exe.execute(f"rm -f {wpat} 2>/dev/null; true")
            exe.execute(f"ln -sf {env['wrf_binary']} {wrf_run}/wrf.exe 2>/dev/null; true")
            exe.execute(f"ln -sf {env['real_binary']} {wrf_run}/real.exe 2>/dev/null; true")
            exe.execute(f"ln -sf {wps_run}/met_em.d0* {wrf_run}/ 2>/dev/null; true")

            preflight = _validate_wrf_runtime_directory(
                exe,
                wrf_run,
                Path(config_dir) / "namelist.input" if config_dir else None,
            )
            phases["runtime_preflight"] = preflight
            if preflight.get("status") == "failed":
                message = preflight.get("error", "WRF runtime directory preflight failed")
                return ServiceResult.failed(
                    ServiceError(
                        code=ErrorCodes.PROVIDER_RUN_FAILED,
                        message=message,
                        recoverable=True,
                    ),
                    data=_provider_diagnostics(
                        "runtime_preflight",
                        phases,
                        wps_run,
                        wrf_run,
                        remote_run_root,
                        wps_archive_dir,
                        config_dir,
                        message,
                        {"runtime_preflight": preflight},
                    ),
                )

            # real.exe runs directly. Do not write low-level MPI decomposition
            # into namelist.input for this step; WRF can auto-decompose later
            # when wrf.exe is launched with mpirun.
            _, out_real, err_real = exe.execute(f"cd {wrf_run} && rm -f wrfinput_d0* wrfbdy_d0* 2>/dev/null && ./real.exe 2>&1; true", timeout=3600)
            _, rsl_error_tail, _ = exe.execute(
                f"tail -120 {wrf_run}/rsl.error.0000 2>/dev/null || true"
            )
            _, rsl_out_tail, _ = exe.execute(
                f"tail -120 {wrf_run}/rsl.out.0000 2>/dev/null || true"
            )
            phases["real"] = {
                "stdout_tail": out_real[-3000:] if out_real else "",
                "stderr_tail": err_real[-3000:] if err_real else "",
                "rsl_error_tail": rsl_error_tail[-3000:] if rsl_error_tail else "",
                "rsl_out_tail": rsl_out_tail[-3000:] if rsl_out_tail else "",
            }
            time.sleep(3)
            _, out, _ = exe.execute(f"test -f {wrf_run}/wrfinput_d01 && echo OK || echo MISSING")
            if "MISSING" in out:
                return ServiceResult.failed(
                    ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message="WRF real.exe failed to produce wrfinput", recoverable=False),
                    data=_provider_diagnostics(
                        "real",
                        phases,
                        wps_run,
                        wrf_run,
                        remote_run_root,
                        wps_archive_dir,
                        config_dir,
                        "WRF real.exe failed to produce wrfinput",
                    ),
                )

            # Use the MPI layout computed from domain sizes. The layout is not
            # written into namelist.input; WRF keeps its own automatic
            # decomposition unless the user has explicitly supplied one.
            mpi = int(mpi_layout.get("mpi_ranks") or 0)
            if mpi <= 0:
                _, dom_out, _ = exe.execute(f"ls {wps_run}/met_em.d0* 2>/dev/null | head -1")
                mpi = _compute_mpi_ranks(exe, dom_out.strip(), env.get("mpi_ranks_per_10k_cells", 1))

            exe.execute(f"cd {wrf_run} && nohup mpirun -n {mpi} ./wrf.exe > wrf_stdout.log 2>&1 & echo $!")
            submitted_wrf = True

            # 从远程 namelist.input 读取总模拟时长
            total_seconds = 0
            try:
                _, nl_out, _ = exe.execute(
                    f"grep -E 'run_days|run_hours|run_minutes|run_seconds' {wrf_run}/namelist.input 2>/dev/null"
                )
                rd = rh = rm = rs = 0
                for line in nl_out.split("\n"):
                    m = re.search(r"run_days\s*=\s*(\d+)", line)
                    if m: rd = int(m.group(1))
                    m = re.search(r"run_hours\s*=\s*(\d+)", line)
                    if m: rh = int(m.group(1))
                    m = re.search(r"run_minutes\s*=\s*(\d+)", line)
                    if m: rm = int(m.group(1))
                    m = re.search(r"run_seconds\s*=\s*(\d+)", line)
                    if m: rs = int(m.group(1))
                total_seconds = rd * 86400 + rh * 3600 + rm * 60 + rs
            except Exception:
                pass

            count, poll_error = _poll(
                exe,
                wpat,
                pid_cmd="pgrep -f 'mpirun.*wrf.exe'",
                wrf_run_dir=wrf_run,
                total_seconds=total_seconds,
            )
            if count < 0:
                _, rsl_tail, _ = exe.execute(f"tail -80 {wrf_run}/rsl.error.0000 2>/dev/null")
                phases["wrf"] = {"status": "crashed", "rsl_tail": rsl_tail[-3000:] if rsl_tail else ""}
                failure_message = poll_error or "WRF job crashed (MPI abort)"
                err = ServiceError(
                    code=ErrorCodes.PROVIDER_RUN_FAILED,
                    message=failure_message,
                    recoverable=False,
                    log_tail=[rsl_tail[-2000:] if rsl_tail else ""],
                )
                return ServiceResult.failed(
                    error=err,
                    data=_provider_diagnostics(
                        "wrf",
                        phases,
                        wps_run,
                        wrf_run,
                        remote_run_root,
                        wps_archive_dir,
                        config_dir,
                        failure_message,
                    ),
                )

            fdda_check = _verify_fdda_ingestion(exe, wrf_run, config_dir)
            phases["fdda_verify"] = fdda_check
        else:
            count = _count_files(exe, wpat)

        if mode in {"real", "reuse"} and count == 0:
            return ServiceResult.failed(
                ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message="WRF: no wrfout files", recoverable=False),
                data=_provider_diagnostics(
                    "wrf",
                    phases,
                    wps_run,
                    wrf_run,
                    remote_run_root,
                    wps_archive_dir,
                    config_dir,
                    "WRF: no wrfout files",
                    {
                        "wrfout_count": count,
                        "missing_files": ["wrfout_d0*"],
                        "validation_status": "failed",
                    },
                ),
            )

        domains = _detect_domains(exe, wpat)
        monitor = f"ssh {srv.connection.username}@{srv.connection.host} 'tail -f {wrf_run}/rsl.error.0000'" if submitted_wrf else ""

        wrfout_files: list[str] = []
        if mode == "real":
            _, fout, _ = exe.execute(f"ls {wrf_run}/wrfout_d0* 2>/dev/null")
            wrfout_files = [f.strip() for f in fout.split("\n") if f.strip()]

        return ServiceResult.succeeded(
            message=f"WRF: WPS({met_em_count}) + WRF({count}, d{domains}, mpi={mpi if submitted_wrf else 'N/A'})",
            data={"phases": phases,
                  "stage": "wrf",
                  "wps": {
                      "submitted": submitted_wps,
                      "met_em_count": met_em_count,
                      "wps_dir": wps_run,
                      "wps_archive_dir": wps_archive_dir,
                      "met_em_metadata": met_em_metadata,
                  },
                  "wrf": {"submitted": submitted_wrf, "wrfout_count": count, "wrfout_domains": domains,
                          "wrf_run_dir": wrf_run, "remote_run_dir": remote_run_root,
                          "wrfout_files": wrfout_files},
                  "diagnostics": _provider_diagnostics(
                      "wrf",
                      phases,
                      wps_run,
                      wrf_run,
                      remote_run_root,
                      wps_archive_dir,
                      config_dir,
                      f"WRF: WPS({met_em_count}) + WRF({count}, d{domains})",
                      {
                          "wrfout_count": count,
                          "met_em_count": met_em_count,
                          "generated_files": {
                              "wrfout": wrfout_files,
                              "remote_run_dir": remote_run_root,
                          },
                          "missing_files": [],
                          "validation_status": "runtime_outputs_present",
                      },
                  ),
                  "monitor_hint": monitor,
                  "artifacts": [f"art_wps_output_{case_id}", f"art_wrfout_{case_id}"]},
            artifacts=[f"art_wps_output_{case_id}", f"art_wrfout_{case_id}"])
    except Exception as e:
        return ServiceResult.failed(ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message=str(e), recoverable=True))


# ── internal ───────────────────────────────────────────────────────────

def _connect():
    """从 user_config.yaml 读取配置，建立 SSH 连接。"""
    from pathlib import Path
    from app.services.ssh_skill_client import get_shared_client

    # 直接从 user_config.yaml 读取
    cfg_path = Path(__file__).resolve().parent.parent.parent / "config" / "user_config.yaml"
    if not cfg_path.exists():
        raise RuntimeError(f"配置文件不存在: {cfg_path}")
    try:
        import yaml
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    except ImportError:
        import json
        # 降级：用 json 读（YAML 兼容 JSON）
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))

    server_cfg = raw.get("server", {})
    wrf_cfg = raw.get("wrf", {})
    data_cfg = raw.get("data", {})
    wrf_home = wrf_cfg.get("home", "/home/user/Build_WRF")
    wps_sub = wrf_cfg.get("wps_dir", "WPS")
    wrf_run_sub = wrf_cfg.get("wrf_run_dir", "WRF/test/em_real")
    wrf_exe_sub = wrf_cfg.get("wrf_exe_dir", "WRF/test/em_real")

    nc_lib = f"{wrf_home}/LIBRARIES/netcdf/lib"
    mp_bin = f"{wrf_home}/LIBRARIES/mpich/bin"

    exe = get_shared_client()
    exe._env = f"export LD_LIBRARY_PATH={nc_lib}:$LD_LIBRARY_PATH && export PATH={mp_bin}:$PATH && "

    # 返回简易 srv 对象
    class _Srv:
        pass
    srv = _Srv()
    srv.connection = _Srv()
    srv.connection.username = server_cfg.get("username", "user")
    srv.connection.host = server_cfg.get("host", "example.host")
    srv.paths = _Srv()
    srv.paths.wps_dir = f"{wrf_home}/{wps_sub}"
    srv.paths.wrf_run_dir = f"{wrf_home}/{wrf_run_sub}"
    srv.paths.wrf_binary = f"{wrf_home}/{wrf_exe_sub}/wrf.exe"
    srv.paths.real_binary = f"{wrf_home}/{wrf_exe_sub}/real.exe"
    # 优先使用配置中的数据路径，否则用默认
    srv.paths.era5_dir = data_cfg.get("remote_path", f"{wrf_home}/data/ERA5")
    srv.wrf_environment = {
        "reference_wrf_dir": f"{wrf_home}/WRF",
    }
    return exe, srv


def _get_env(srv) -> dict:
    """Extract unified WRF environment from remote config."""
    p = srv.paths
    we = getattr(srv, "wrf_environment", {}) if hasattr(srv, "wrf_environment") else {}
    return {
        "wps_dir": getattr(p, "wps_dir", "/home/user/Build_WRF/WPS"),
        "wrf_run_dir": getattr(p, "wrf_run_dir", "/home/user/Build_WRF/WRF/test/em_real"),
        "wrf_binary": getattr(p, "wrf_binary", "/home/user/Build_WRF/WRF/main/wrf.exe"),
        "real_binary": getattr(p, "real_binary", "/home/user/Build_WRF/WRF/main/real.exe"),
        "era5_dir": getattr(p, "era5_dir", "/home/user/Build_WRF/data/ERA5"),
        "reference_wrf_dir": we.get("reference_wrf_dir", "/home/user/Build_WRF/WRF"),
        "camtr_source": we.get("camtr_source", ""),
        "mpi_ranks_per_10k_cells": we.get("mpi_ranks_per_10k_cells", 1),
    }


def _stage_wrf_runtime_dependencies(
    exe,
    reference_wrf_dir: str,
    wrf_run: str,
    namelist_path: Path | None,
    env: dict[str, Any],
) -> dict[str, Any]:
    """Link static WRF runtime dependencies into the isolated run directory."""
    reference_run = f"{reference_wrf_dir}/run"
    command = f"""
wr={_shq(wrf_run)}
rr={_shq(reference_run)}
if [ ! -d "$rr" ]; then
  echo "STATUS failed"
  echo "MISSING_REFERENCE_RUN $rr"
  exit 0
fi
mkdir -p "$wr"
count=0
for f in "$rr"/*; do
  [ -e "$f" ] || continue
  bn=$(basename "$f")
  case "$bn" in
    wrf.exe|real.exe|namelist.input|namelist.output|rsl.*|wrfout*|wrfrst*|wrfinput*|wrfbdy*|met_em*) continue ;;
  esac
  if [ ! -e "$wr/$bn" ]; then
    ln -sfn "$f" "$wr/$bn" 2>/dev/null && count=$((count+1))
  fi
done
echo "STATUS ok"
echo "LINKED_COUNT $count"
"""
    _, output, error = exe.execute(command)
    result: dict[str, Any] = {
        "status": "ok" if "STATUS ok" in (output or "") else "failed",
        "reference_run": reference_run,
        "output_tail": (output or "")[-2000:],
        "stderr_tail": (error or "")[-1000:],
        "ghg_input": _read_namelist_int(namelist_path, "ghg_input"),
    }
    if result["status"] == "failed":
        result["error"] = "WRF reference run directory is missing"
        return result

    # WRF 4.4+ commonly defaults ghg_input to 1. If the namelist does not
    # explicitly disable it, the exact CAMtr_volume_mixing_ratio filename must
    # exist in the run directory.
    ghg_input = result["ghg_input"]
    if ghg_input is None or ghg_input != 0:
        camtr_result = _ensure_named_runtime_dependency(
            exe,
            reference_wrf_dir,
            wrf_run,
            "CAMtr_volume_mixing_ratio",
            [
                env.get("camtr_source", ""),
                f"{reference_run}/CAMtr_volume_mixing_ratio",
                f"{reference_run}/CAMtr_volume_mixing_ratio.SSP245",
                f"{reference_wrf_dir}/test/em_real/CAMtr_volume_mixing_ratio",
            ],
            glob_pattern=f"{reference_run}/CAMtr_volume_mixing_ratio.*",
        )
        result["conditional_dependencies"] = [camtr_result]
        if camtr_result.get("status") == "failed":
            result["status"] = "failed"
            result["error"] = camtr_result.get("error", "missing conditional WRF runtime dependency")
    return result


def _ensure_named_runtime_dependency(
    exe,
    reference_wrf_dir: str,
    wrf_run: str,
    target_name: str,
    candidates: list[str],
    *,
    glob_pattern: str = "",
) -> dict[str, Any]:
    """Ensure a runtime dependency with an exact filename exists in wrf_run."""
    candidate_terms = " ".join(_shq(item) for item in candidates if item)
    glob_clause = f" {glob_pattern}" if glob_pattern else ""
    command = f"""
wr={_shq(wrf_run)}
target={_shq(target_name)}
found=""
for f in {candidate_terms}{glob_clause}; do
  [ -e "$f" ] || continue
  found="$f"
  break
done
if [ -n "$found" ]; then
  ln -sfn "$found" "$wr/$target" 2>/dev/null
fi
if [ -e "$wr/$target" ]; then
  echo "STATUS ok"
  readlink -f "$wr/$target" 2>/dev/null || ls -l "$wr/$target"
else
  echo "STATUS failed"
  echo "MISSING $target"
fi
"""
    _, output, error = exe.execute(command)
    ok = "STATUS ok" in (output or "")
    return {
        "name": target_name,
        "status": "ok" if ok else "failed",
        "reference_wrf_dir": reference_wrf_dir,
        "output_tail": (output or "")[-1000:],
        "stderr_tail": (error or "")[-1000:],
        "error": "" if ok else f"missing WRF runtime dependency: {target_name}",
    }


def _validate_wrf_runtime_directory(
    exe,
    wrf_run: str,
    namelist_path: Path | None,
) -> dict[str, Any]:
    """Check the isolated WRF directory before launching real.exe/wrf.exe."""
    ghg_input = _read_namelist_int(namelist_path, "ghg_input")
    require_camtr = ghg_input is None or ghg_input != 0
    camtr_check = "test -e \"$wr/CAMtr_volume_mixing_ratio\" || echo CAMtr_volume_mixing_ratio"
    command = f"""
wr={_shq(wrf_run)}
missing=""
for f in namelist.input real.exe wrf.exe; do
  test -e "$wr/$f" || missing="$missing $f"
done
met_count=$(ls "$wr"/met_em.d0* 2>/dev/null | wc -l)
if [ "$met_count" -eq 0 ]; then
  missing="$missing met_em.d0*"
fi
camtr_missing=""
if {str(require_camtr).lower()}; then
  camtr_missing=$({camtr_check})
  if [ -n "$camtr_missing" ]; then
    missing="$missing $camtr_missing"
  fi
fi
echo "MET_EM_COUNT $met_count"
if [ -n "$missing" ]; then
  echo "STATUS failed"
  echo "MISSING$missing"
else
  echo "STATUS ok"
fi
"""
    _, output, error = exe.execute(command)
    missing: list[str] = []
    for line in (output or "").splitlines():
        if line.startswith("MISSING"):
            missing = [item for item in line.replace("MISSING", "", 1).strip().split() if item]
            break
    met_count = 0
    match = re.search(r"MET_EM_COUNT\s+(\d+)", output or "")
    if match:
        met_count = int(match.group(1))
    status = "failed" if missing else "ok"
    return {
        "status": status,
        "missing_files": missing,
        "met_em_count": met_count,
        "ghg_input": ghg_input,
        "requires_camtr_volume_mixing_ratio": require_camtr,
        "output_tail": (output or "")[-2000:],
        "stderr_tail": (error or "")[-1000:],
        "error": f"WRF runtime directory missing required files: {', '.join(missing)}" if missing else "",
    }


def _read_namelist_int(path: Path | None, key: str) -> int | None:
    """Read a scalar integer namelist value using a narrow text scan."""
    if not path or not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(rf"(?im)^\s*{re.escape(key)}\s*=\s*(-?\d+)", text)
    return int(match.group(1)) if match else None


def _shq(value: str) -> str:
    """Quote a remote shell argument."""
    return shlex.quote(str(value))


def _prepare_remote_wps_workspace(exe, reference_wps_dir: str, wps_run: str) -> None:
    """在本次运行目录中链接 WPS 可执行文件和固定资源。"""
    linked_items = (
        "geogrid.exe",
        "ungrib.exe",
        "metgrid.exe",
        "link_grib.csh",
        "geogrid",
        "ungrib",
        "metgrid",
    )
    command = " && ".join(
        f"ln -sfn {reference_wps_dir}/{item} {wps_run}/{item}"
        for item in linked_items
    )
    ec, out, err = exe.execute(command)
    if ec != 0:
        detail = (err or out or "").strip()
        raise RuntimeError(
            f"failed to prepare isolated WPS workspace {wps_run}: {detail}"
        )


def _collect_met_em_metadata(exe, wps_dir: str) -> dict[str, Any]:
    """读取 met_em 文件真实维度，供后续 namelist.input 生成使用。"""
    _, files_out, _ = exe.execute(f"ls {wps_dir}/met_em.d0* 2>/dev/null")
    files = [line.strip() for line in files_out.splitlines() if line.strip()]
    files_by_domain: dict[str, list[str]] = {}
    for remote_path in files:
        match = re.search(
            r"met_em\.(d\d+)\.(\d{4}-\d{2}-\d{2}_\d{2}:\d{2}:\d{2})",
            remote_path,
        )
        if not match:
            continue
        files_by_domain.setdefault(match.group(1), []).append(remote_path)

    domains: dict[str, dict[str, Any]] = {}
    for domain, domain_files in sorted(files_by_domain.items()):
        domain_files.sort()
        timestamps = []
        for item in domain_files:
            match = re.search(
                r"met_em\.d\d+\.(\d{4}-\d{2}-\d{2}_\d{2}:\d{2}:\d{2})",
                item,
            )
            if match:
                timestamps.append(match.group(1))
        _, header, _ = exe.execute(f"ncdump -h {domain_files[0]} 2>/dev/null")
        domains[domain] = {
            "file_count": len(domain_files),
            "first_file": domain_files[0],
            "last_file": domain_files[-1],
            "first_time": timestamps[0] if timestamps else "",
            "last_time": timestamps[-1] if timestamps else "",
            "dimensions": {
                "west_east": _ncdump_dimension(header, "west_east"),
                "south_north": _ncdump_dimension(header, "south_north"),
                "num_metgrid_levels": _ncdump_dimension(
                    header,
                    "num_metgrid_levels",
                ),
                "num_metgrid_soil_levels": _ncdump_dimension(
                    header,
                    "num_metgrid_soil_levels",
                ),
            },
        }

    level_values = {
        item["dimensions"]["num_metgrid_levels"]
        for item in domains.values()
        if item["dimensions"].get("num_metgrid_levels") is not None
    }
    soil_level_values = {
        item["dimensions"]["num_metgrid_soil_levels"]
        for item in domains.values()
        if item["dimensions"].get("num_metgrid_soil_levels") is not None
    }
    return {
        "met_em_count": len(files),
        "wps_dir": wps_dir,
        "domains": domains,
        "num_metgrid_levels": (
            next(iter(level_values)) if len(level_values) == 1 else sorted(level_values)
        ),
        "num_metgrid_soil_levels": (
            next(iter(soil_level_values))
            if len(soil_level_values) == 1
            else sorted(soil_level_values)
        ),
    }


def _compute_mpi_ranks(exe, met_em_file: str, per_10k: int = 1) -> int:
    """Dynamic MPI ranks from innermost domain grid size."""
    try:
        _, out, _ = exe.execute(
            f"python3 -c \"import xarray as xr; ds=xr.open_dataset('{met_em_file}'); "
            f"print(ds.dims.get('west_east',0), ds.dims.get('south_north',0), ds.dims.get('num_metgrid_levels',0))\" 2>/dev/null"
        )
        parts = out.strip().split()
        if len(parts) == 3:
            cells = int(parts[0]) * int(parts[1]) * int(parts[2])
            return max(1, min(8, cells // (10000 // max(1, per_10k))))
    except Exception:
        pass
    return 4  # sensible default for 91x91 grid


def _prepare_wrf_mpi_layout(
    namelist_path: Path,
    max_ranks: int = 8,
    min_patch_cells: int = 10,
) -> dict[str, Any]:
    """Compute a safe WRF MPI rank suggestion without editing namelist.input."""
    if not namelist_path.is_file():
        return {"status": "skipped", "mpi_ranks": 0}

    text = namelist_path.read_text(encoding="utf-8")
    max_dom = _namelist_text_int(text, "max_dom")
    e_we = _namelist_text_ints(text, "e_we")
    e_sn = _namelist_text_ints(text, "e_sn")
    if max_dom is None or not e_we or not e_sn:
        return {
            "status": "failed",
            "error": "cannot determine WRF MPI layout: missing max_dom/e_we/e_sn",
        }

    domain_count = min(max_dom, len(e_we), len(e_sn))
    domains = list(zip(e_we[:domain_count], e_sn[:domain_count]))
    layout = _select_safe_mpi_layout(
        domains,
        max_ranks=max_ranks,
        min_patch_cells=min_patch_cells,
    )
    if layout is None:
        return {
            "status": "failed",
            "error": (
                "cannot find safe WRF MPI layout: "
                f"domains={domains}, max_ranks={max_ranks}, "
                f"min_patch_cells={min_patch_cells}"
            ),
        }

    return {
        "status": "succeeded",
        "mpi_ranks": layout["mpi_ranks"],
        "nproc_x": layout["nproc_x"],
        "nproc_y": layout["nproc_y"],
        "domains": [{"e_we": item[0], "e_sn": item[1]} for item in domains],
        "min_patch_cells": min_patch_cells,
        "changed": False,
        "namelist_modified": False,
    }


def _select_safe_mpi_layout(
    domains: list[tuple[int, int]],
    max_ranks: int = 8,
    min_patch_cells: int = 10,
) -> dict[str, int] | None:
    """Choose the fastest safe WRF decomposition for all nested domains."""
    candidates: list[dict[str, int]] = []
    for nproc_x in range(1, max_ranks + 1):
        for nproc_y in range(1, max_ranks + 1):
            mpi_ranks = nproc_x * nproc_y
            if mpi_ranks > max_ranks:
                continue
            if all(
                e_we // nproc_x >= min_patch_cells
                and e_sn // nproc_y >= min_patch_cells
                for e_we, e_sn in domains
            ):
                balance = abs(nproc_x - nproc_y)
                candidates.append(
                    {
                        "nproc_x": nproc_x,
                        "nproc_y": nproc_y,
                        "mpi_ranks": mpi_ranks,
                        "balance": balance,
                    }
                )
    if not candidates:
        return None
    selected = sorted(
        candidates,
        key=lambda item: (item["mpi_ranks"], -item["balance"]),
        reverse=True,
    )[0]
    return {
        "nproc_x": selected["nproc_x"],
        "nproc_y": selected["nproc_y"],
        "mpi_ranks": selected["mpi_ranks"],
    }


def _namelist_text_int(text: str, key: str) -> int | None:
    """Read the first integer value for a namelist key from raw text."""
    values = _namelist_text_ints(text, key)
    return values[0] if values else None


def _namelist_text_ints(text: str, key: str) -> list[int]:
    """Read integer list values for a namelist key from raw text."""
    match = re.search(rf"(?im)^\s*{re.escape(key)}\s*=\s*([^/\n]+)", text)
    if not match:
        return []
    return [int(value) for value in re.findall(r"[-+]?\d+", match.group(1))]


def _set_namelist_scalar(text: str, group: str, key: str, value: int) -> str:
    """Set or insert a scalar value inside a namelist group."""
    group_match = re.search(
        rf"(?ims)^(\s*&{re.escape(group)}\b.*?^\s*/\s*$)",
        text,
    )
    if not group_match:
        return text

    block = group_match.group(1)
    key_pattern = rf"(?im)^(\s*{re.escape(key)}\s*=\s*)[^,\n/]+,?\s*$"
    replacement = rf"\g<1>{value},"
    if re.search(key_pattern, block):
        new_block = re.sub(key_pattern, replacement, block)
    else:
        close_match = re.search(r"(?m)^\s*/\s*$", block)
        if not close_match:
            return text
        insert = f" nproc_x                             = {value},\n"
        if key != "nproc_x":
            insert = f" {key:<36}= {value},\n"
        new_block = block[: close_match.start()] + insert + block[close_match.start() :]
    return text[: group_match.start(1)] + new_block + text[group_match.end(1) :]


def _validate_met_em_gate(exe, wps_dir: str, config_dir: Path) -> dict[str, Any]:
    """检查本次 metgrid 产物能否作为当前 namelist 的 real.exe 输入。"""
    namelist_path = config_dir / "namelist.input"
    if not namelist_path.is_file():
        return {
            "status": "failed",
            "error": f"missing local namelist.input: {namelist_path}",
        }

    try:
        from app.functions.namelist_pair_validation import parse_namelist_file

        namelist = parse_namelist_file(namelist_path)
        domains = namelist["domains"]
        time_control = namelist["time_control"]
    except Exception as exc:
        return {
            "status": "failed",
            "error": f"cannot parse local namelist.input: {exc}",
        }

    max_dom = _namelist_int(domains.get("max_dom"))
    if max_dom is None:
        return {"status": "failed", "error": "namelist.input has no valid max_dom"}

    _, files_out, _ = exe.execute(f"ls {wps_dir}/met_em.d0* 2>/dev/null")
    files = [line.strip() for line in files_out.splitlines() if line.strip()]
    if not files:
        return {"status": "failed", "error": "no remote met_em files found"}

    files_by_domain: dict[int, list[str]] = {}
    for remote_path in files:
        match = re.search(r"met_em\.d(\d+)\.(\d{4}-\d{2}-\d{2}_\d{2}:\d{2}:\d{2})", remote_path)
        if not match:
            continue
        files_by_domain.setdefault(int(match.group(1)), []).append(remote_path)

    expected_domains = set(range(1, max_dom + 1))
    found_domains = set(files_by_domain)
    if found_domains != expected_domains:
        return {
            "status": "failed",
            "error": (
                f"met_em domains mismatch: expected {sorted(expected_domains)}, "
                f"found {sorted(found_domains)}"
            ),
        }

    expected_e_we = _namelist_numbers(domains.get("e_we"), max_dom)
    expected_e_sn = _namelist_numbers(domains.get("e_sn"), max_dom)
    expected_levels = _namelist_int(domains.get("num_metgrid_levels"))
    expected_soil_levels = _namelist_int(domains.get("num_metgrid_soil_levels"))
    expected_times = _namelist_time_bounds(time_control, max_dom)
    actual_dimensions: dict[str, dict[str, int | None]] = {}
    errors: list[str] = []

    for domain, domain_files in sorted(files_by_domain.items()):
        domain_files.sort()
        timestamps = {
            match.group(1)
            for item in domain_files
            if (match := re.search(
                r"met_em\.d\d+\.(\d{4}-\d{2}-\d{2}_\d{2}:\d{2}:\d{2})",
                item,
            ))
        }
        start, end = expected_times.get(domain, (None, None))
        if start and start not in timestamps:
            errors.append(f"d{domain:02d} met_em missing namelist start time {start}")
        if end and end not in timestamps:
            errors.append(f"d{domain:02d} met_em missing namelist end time {end}")

        _, header, _ = exe.execute(f"ncdump -h {domain_files[0]} 2>/dev/null")
        dimensions = {
            "e_we": _ncdump_dimension(header, "west_east"),
            "e_sn": _ncdump_dimension(header, "south_north"),
            "num_metgrid_levels": _ncdump_dimension(header, "num_metgrid_levels"),
            "num_metgrid_soil_levels": _ncdump_dimension(
                header,
                "num_metgrid_soil_levels",
            ),
        }
        actual_dimensions[f"d{domain:02d}"] = dimensions
        index = domain - 1
        # WRF 的 e_we/e_sn 是质量点网格数；WPS met_em 的 west_east/
        # south_north 是相邻格点间的区间数，因此正常情况下会少 1。
        expected_met_em_e_we = expected_e_we[index] - 1 if expected_e_we else None
        expected_met_em_e_sn = expected_e_sn[index] - 1 if expected_e_sn else None
        if (
            expected_met_em_e_we
            and dimensions["e_we"]
            and dimensions["e_we"] != expected_met_em_e_we
        ):
            errors.append(
                f"d{domain:02d} met_em west_east={dimensions['e_we']} "
                f"but expected namelist e_we - 1={expected_met_em_e_we}"
            )
        if (
            expected_met_em_e_sn
            and dimensions["e_sn"]
            and dimensions["e_sn"] != expected_met_em_e_sn
        ):
            errors.append(
                f"d{domain:02d} met_em south_north={dimensions['e_sn']} "
                f"but expected namelist e_sn - 1={expected_met_em_e_sn}"
            )
        if expected_levels and dimensions["num_metgrid_levels"] and dimensions["num_metgrid_levels"] != expected_levels:
            errors.append(
                f"met_em num_metgrid_levels={dimensions['num_metgrid_levels']} "
                f"but namelist={expected_levels}"
            )
        if expected_soil_levels and dimensions["num_metgrid_soil_levels"] and dimensions["num_metgrid_soil_levels"] != expected_soil_levels:
            errors.append(
                f"met_em num_metgrid_soil_levels={dimensions['num_metgrid_soil_levels']} "
                f"but namelist={expected_soil_levels}"
            )
        if not header:
            errors.append(f"cannot read ncdump header for d{domain:02d} met_em")

    return {
        "status": "failed" if errors else "succeeded",
        "error": "; ".join(errors) if errors else "",
        "met_em_count": len(files),
        "domains": sorted(found_domains),
        "dimensions": actual_dimensions,
    }


def _ncdump_global_numbers(header: str, attribute: str) -> list[float]:
    """从 ncdump 头信息中读取数值型全局属性。"""
    match = re.search(
        rf"(?ims)^\s*:{re.escape(attribute)}\s*=\s*(.*?);",
        header,
    )
    if not match:
        return []
    return [
        float(value)
        for value in re.findall(
            r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][-+]?\d+)?",
            match.group(1),
        )
    ]


def _validate_geo_em_domain_gate(
    exe,
    wps_dir: str,
    domain_requirement: dict[str, Any] | None,
) -> dict[str, Any]:
    """用 geogrid 的真实 geo_em 坐标验证目标 domain 的位置。"""
    if not domain_requirement:
        return {"status": "skipped", "reason": "no domain_requirement"}
    try:
        from app.functions.domain_geometry import (
            haversine_distance_km,
            normalize_domain_requirement,
        )

        requirement = normalize_domain_requirement(domain_requirement)
    except ValueError as exc:
        return {"status": "failed", "error": f"invalid domain_requirement: {exc}"}
    if requirement is None:
        return {"status": "skipped", "reason": "no domain_requirement"}

    domain = requirement["target_domain"]
    remote_path = f"{wps_dir}/geo_em.d{domain:02d}.nc"
    ec, header, stderr = exe.execute(f"ncdump -h {shlex.quote(remote_path)} 2>/dev/null")
    if ec != 0 or not header:
        detail = (stderr or "").strip()
        return {
            "status": "failed",
            "error": f"cannot inspect {remote_path}" + (f": {detail}" if detail else ""),
            "target_domain": f"d{domain:02d}",
        }

    center_latitudes = _ncdump_global_numbers(header, "CEN_LAT")
    center_longitudes = _ncdump_global_numbers(header, "CEN_LON")
    if not center_latitudes or not center_longitudes:
        return {
            "status": "failed",
            "error": f"{remote_path} has no readable CEN_LAT/CEN_LON attributes",
            "target_domain": f"d{domain:02d}",
        }

    center_latitude = center_latitudes[0]
    center_longitude = center_longitudes[0]
    offset_km = haversine_distance_km(
        requirement["latitude"],
        requirement["longitude"],
        center_latitude,
        center_longitude,
    )
    tolerance_km = requirement.get("tolerance_km", 2.0)
    report: dict[str, Any] = {
        "status": "succeeded",
        "mode": requirement["mode"],
        "target_domain": f"d{domain:02d}",
        "target": {
            "latitude": requirement["latitude"],
            "longitude": requirement["longitude"],
        },
        "actual_center": {
            "latitude": center_latitude,
            "longitude": center_longitude,
        },
        "offset_km": offset_km,
        "tolerance_km": tolerance_km,
        "remote_file": remote_path,
    }

    if requirement["mode"] == "center":
        if offset_km > tolerance_km:
            report["status"] = "failed"
            report["error"] = (
                f"geo_em d{domain:02d} center {center_latitude:.5f}N, "
                f"{center_longitude:.5f}E is {offset_km:.1f} km from target "
                f"{requirement['latitude']:.5f}N, {requirement['longitude']:.5f}E "
                f"(tolerance {tolerance_km:.1f} km)"
            )
        return report

    corner_latitudes = _ncdump_global_numbers(header, "corner_lats")
    corner_longitudes = _ncdump_global_numbers(header, "corner_lons")
    if not corner_latitudes or not corner_longitudes:
        report["status"] = "failed"
        report["error"] = f"{remote_path} has no readable corner_lats/corner_lons attributes"
        return report
    min_lat, max_lat = min(corner_latitudes), max(corner_latitudes)
    min_lon, max_lon = min(corner_longitudes), max(corner_longitudes)
    latitude = requirement["latitude"]
    longitude = requirement["longitude"]
    inside = min_lat <= latitude <= max_lat and min_lon <= longitude <= max_lon
    latitude_buffer = min(latitude - min_lat, max_lat - latitude) * 111.0
    longitude_buffer = (
        min(longitude - min_lon, max_lon - longitude)
        * 111.0
        * max(0.01, cos(radians(latitude)))
    )
    edge_buffer_km = min(latitude_buffer, longitude_buffer)
    min_edge_buffer_km = requirement.get("min_edge_buffer_km", 0.0)
    report.update({
        "target_inside_domain": inside,
        "edge_buffer_km": edge_buffer_km,
        "min_edge_buffer_km": min_edge_buffer_km,
        "bounds": {
            "min_latitude": min_lat,
            "max_latitude": max_lat,
            "min_longitude": min_lon,
            "max_longitude": max_lon,
        },
    })
    if not inside or edge_buffer_km < min_edge_buffer_km:
        report["status"] = "failed"
        report["error"] = (
            f"geo_em d{domain:02d} does not satisfy target coverage: "
            f"inside={inside}, edge_buffer={edge_buffer_km:.1f} km, "
            f"required={min_edge_buffer_km:.1f} km"
        )
    return report


def _namelist_int(value: Any) -> int | None:
    """将 namelist 中的单值参数转换为整数。"""
    values = value if isinstance(value, list) else [value]
    try:
        return int(float(values[0]))
    except (IndexError, TypeError, ValueError):
        return None


def _namelist_numbers(value: Any, count: int) -> list[int] | None:
    """将每个 domain 的 namelist 数组转换为整数列表。"""
    values = value if isinstance(value, list) else [value]
    if len(values) != count:
        return None
    try:
        return [int(float(item)) for item in values]
    except (TypeError, ValueError):
        return None


def _namelist_time_bounds(
    time_control: dict[str, Any],
    max_dom: int,
) -> dict[int, tuple[str | None, str | None]]:
    """从 WRF &time_control 组装每个 domain 的起止时间。"""
    result: dict[int, tuple[str | None, str | None]] = {}
    for domain in range(max_dom):
        values: list[str | None] = []
        for prefix in ("start", "end"):
            fields = []
            for field in ("year", "month", "day", "hour", "minute", "second"):
                items = time_control.get(f"{prefix}_{field}")
                items = items if isinstance(items, list) else [items]
                try:
                    fields.append(int(float(items[domain])))
                except (IndexError, TypeError, ValueError):
                    fields = []
                    break
            values.append(
                (
                    f"{fields[0]:04d}-{fields[1]:02d}-{fields[2]:02d}_"
                    f"{fields[3]:02d}:{fields[4]:02d}:{fields[5]:02d}"
                )
                if len(fields) == 6
                else None
            )
        result[domain + 1] = (values[0], values[1])
    return result


def _ncdump_dimension(header: str, name: str) -> int | None:
    """从 ncdump -h 输出读取一个维度长度。"""
    match = re.search(rf"\b{re.escape(name)}\s*=\s*(\d+)\s*;", header or "")
    return int(match.group(1)) if match else None


def _count_files(exe, pattern: str) -> int:
    _, out, _ = exe.execute(f"ls {pattern} 2>/dev/null | wc -l")
    return int(out.strip()) if out.strip().isdigit() else 0


def _provider_diagnostics(
    stage: str,
    phases: dict[str, Any],
    wps_dir: str,
    wrf_run: str,
    remote_run_root: str,
    wps_archive_dir: str,
    config_dir: str,
    message: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a compact, structured diagnostic payload for run_wrf callers."""
    stdout_tail: dict[str, str] = {}
    stderr_tail: dict[str, str] = {}
    for name, payload in phases.items():
        if not isinstance(payload, dict):
            continue
        stdout = (
            payload.get("stdout_tail")
            or payload.get("output_tail")
            or payload.get("rsl_tail")
            or payload.get("rsl_error_tail")
            or payload.get("log_tail")
        )
        stderr = payload.get("stderr_tail") or ""
        if stdout:
            stdout_tail[name] = str(stdout)
        if stderr:
            stderr_tail[name] = str(stderr)

    log_paths = {
        "geogrid": f"{wps_dir}/geogrid.log",
        "ungrib": f"{wps_dir}/ungrib.log",
        "metgrid": f"{wps_dir}/metgrid.log",
        "real": f"{wrf_run}/rsl.error.0000",
        "real_out": f"{wrf_run}/rsl.out.0000",
        "wrf": f"{wrf_run}/wrf_stdout.log",
        "wrf_rsl": f"{wrf_run}/rsl.error.0000",
    }
    if stage in log_paths:
        ordered_log_paths = {stage: log_paths[stage]}
        ordered_log_paths.update(
            {key: value for key, value in log_paths.items() if key != stage}
        )
    else:
        ordered_log_paths = log_paths

    diagnostics = {
        "stage": stage,
        "message": message,
        "remote_dirs": {
            "remote_run_dir": remote_run_root,
            "wps_dir": wps_dir,
            "wps_archive_dir": wps_archive_dir,
            "wrf_run_dir": wrf_run,
        },
        "config_dir": config_dir,
        "log_paths": ordered_log_paths,
        "stdout_tail": stdout_tail,
        "stderr_tail": stderr_tail,
    }
    if extra:
        diagnostics.update(extra)
    return diagnostics


def _parse_active_obs_domains(namelist_text: str) -> list[int]:
    match = re.search(r"obs_nudge_opt\s*=\s*([^/\n]+)", namelist_text, re.IGNORECASE)
    if not match:
        return []
    values = re.findall(r"[-+]?\d+", match.group(1))
    return [index for index, value in enumerate(values, 1) if int(value) != 0]


def _safe_local_filename(name: str) -> str:
    """Return a filename safe for Windows local temp paths."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)


def _fdda_temp_root() -> Path:
    """返回 FDDA 的短路径临时目录，避免 Windows 路径长度限制。"""
    root = _V4_ROOT / "data" / "tmp" / "fdda"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _prepare_fdda_inputs(exe, wps_dir: str, config_dir: Path) -> dict[str, Any]:
    namelist = config_dir / "namelist.input"
    if not namelist.exists():
        return {"status": "skipped", "enabled": False}
    domains = _parse_active_obs_domains(namelist.read_text(encoding="utf-8"))
    if not domains:
        return {"status": "skipped", "enabled": False}

    from app.data_sources.handlers.radar.obs_domain import validate_obs_domain

    missing = []
    for domain in domains:
        existing = config_dir / f"OBS_DOMAIN{domain}01"
        if existing.exists() and validate_obs_domain(existing)["valid"]:
            continue
        missing.append(domain)
    if not missing:
        return {"status": "succeeded", "enabled": True, "domains": domains, "generated": []}

    obs_files = sorted(config_dir.rglob("*.obs"))
    if not obs_files:
        return {
            "status": "failed",
            "enabled": True,
            "error": "no radar .obs files under config_dir",
        }
    obs_dir = obs_files[0].parent
    generated: list[str] = []

    with tempfile.TemporaryDirectory(
        prefix="met_em_",
        dir=str(_fdda_temp_root()),
    ) as temp_dir:
        for domain in missing:
            _, remote_out, _ = exe.execute(
                f"ls {wps_dir}/met_em.d0{domain}.* 2>/dev/null | head -1"
            )
            remote_met = remote_out.strip()
            if not remote_met:
                return {
                    "status": "failed",
                    "enabled": True,
                    "error": f"missing met_em for active FDDA domain d{domain:02d}",
                }
            local_met = Path(temp_dir) / _safe_local_filename(Path(remote_met).name)
            if not exe.download_file(remote_met, local_met):
                transfer_error = getattr(exe, "last_transfer_error", "") or getattr(
                    exe, "_last_transfer_error", ""
                )
                suffix = f"; {transfer_error}" if transfer_error else ""
                return {
                    "status": "failed",
                    "enabled": True,
                    "error": f"failed to download {remote_met} to {local_met}{suffix}",
                }

            from agent.tools.obsgrid.tools import _handle_prepare_radar_obsgrid

            raw = _handle_prepare_radar_obsgrid.entrypoint(
                obs_dir=str(obs_dir),
                output_dir=str(config_dir),
                domain=domain,
                met_em_dir=temp_dir,
            )
            result = json.loads(raw)
            if result.get("status") != "succeeded":
                return {
                    "status": "failed",
                    "enabled": True,
                    "error": result.get("error", f"OBS_DOMAIN d{domain:02d} generation failed"),
                    "obsgrid_result": result,
                }
            generated.append(result["file"])

    return {
        "status": "succeeded",
        "enabled": True,
        "domains": domains,
        "generated": generated,
    }


def _verify_fdda_ingestion(exe, wrf_run: str, config_dir: str) -> dict[str, Any]:
    namelist = Path(config_dir) / "namelist.input" if config_dir else None
    if not namelist or not namelist.exists():
        return {"enabled": False, "verified": True, "status": "disabled"}
    domains = _parse_active_obs_domains(namelist.read_text(encoding="utf-8"))
    if not domains:
        return {"enabled": False, "verified": True, "status": "disabled"}

    _, output, _ = exe.execute(
        f"grep -hE 'NSTA[[:space:]]*=|IN4DOB|ERROB|NUDOB|OBSERVATION NUDGING IS ACTIVATED' "
        f"{wrf_run}/rsl.out.0000 {wrf_run}/rsl.error.0000 "
        f"{wrf_run}/wrf_stdout.log 2>/dev/null | tail -200"
    )
    counts = [int(value) for value in re.findall(r"NSTA\s*=\s*(\d+)", output or "")]
    max_count = max(counts) if counts else None
    activated = "OBSERVATION NUDGING IS ACTIVATED" in (output or "").upper()
    if max_count is None:
        return {
            "enabled": True,
            "verified": False,
            "status": "unconfirmed",
            "domains": domains,
            "observations_read": max_count,
            "nudging_activated": activated,
            "warning": (
                "WRF completed, but the available log evidence does not confirm "
                "how many FDDA observations were ingested"
            ),
            "log_tail": (output or "")[-2000:],
        }
    if max_count <= 0:
        return {
            "enabled": True,
            "verified": False,
            "status": "confirmed_zero",
            "domains": domains,
            "observations_read": max_count,
            "nudging_activated": activated,
            "warning": "WRF log explicitly reports zero FDDA observations",
            "log_tail": (output or "")[-2000:],
        }
    return {
        "enabled": True,
        "verified": True,
        "status": "confirmed",
        "domains": domains,
        "observations_read": max_count,
        "nudging_activated": activated,
        "log_tail": (output or "")[-2000:],
    }


def _wrf_monitor_stalled(
    now: float,
    last_progress_at: float,
    stall_timeout: int,
) -> bool:
    """判断 WRF 是否已经连续过久没有产生任何模拟进展。"""
    return stall_timeout > 0 and now - last_progress_at >= stall_timeout


def _poll(exe, pattern, pid_cmd="", timeout=14400, interval=30,
          wrf_run_dir="", total_seconds=0):
    """轮询等待 wrfout 文件生成，可选解析 RSL 日志上报进度。

    Args:
        exe: SSH 客户端
        pattern: wrfout 文件 glob 模式
        pid_cmd: 检查进程存活的命令
        timeout: 连续无模拟进展的超时秒数；有新 timing 或新输出时重新计时
        interval: 初始轮询间隔
        wrf_run_dir: WRF 运行目录（用于读取 RSL 日志）
        total_seconds: 模拟总时长秒数（用于计算进度百分比）
    """
    dead = 0
    sim_start = None     # 首次 Timing for main 的解析时间
    poll_start = time.time()
    last_progress_at = poll_start
    last_output_count = -1
    last_sim_time = ""
    current_interval = interval
    last_log_percent = -100.0
    last_log_at = 0.0
    last_seen_percent = 0.0
    _timing_re = r"Timing for main:\s*time\s+(\d{4}-\d{2}-\d{2}_\d{2}:\d{2}:\d{2})\s+on\s+domain\s+(\d+)"
    output_progress = (
        _estimate_wrf_output_plan(exe, wrf_run_dir, total_seconds)
        if wrf_run_dir
        else {"expected_output_count": 0}
    )
    expected_output_count = int(output_progress.get("expected_output_count") or 0)

    _software_progress_log("WRF", 0.0, status="monitoring")

    while True:
        # a) 检查 wrfout 文件
        c = _count_files(exe, pattern)

        # b) 进程保活检查
        if pid_cmd:
            ec2, out2, _ = exe.execute(pid_cmd)
            if ec2 or not out2.strip():
                dead += 1
                if dead >= 2:
                    completion = _wrf_completion_evidence(
                        exe,
                        wrf_run_dir,
                        c,
                        expected_output_count,
                    )
                    if completion["complete"]:
                        _emit_event("wrf_progress", {"percent": 100, "done": True})
                        _software_progress_log("WRF", 100.0, status="done", outputs=c)
                        return c, ""
                    error = completion["reason"]
                    _emit_event("wrf_progress", {"percent": -1, "error": error})
                    _software_progress_log("WRF", last_seen_percent, status="failed", error=error)
                    return -1, error
            else:
                dead = 0

        # c) 进度解析（始终发射事件，至少包含已用时间）
        elapsed_wall = int(time.time() - poll_start)
        percent = 0.0
        current_time_str = ""
        sim_start_str = ""
        eta = 0
        has_timing_progress = False

        if wrf_run_dir and total_seconds > 0:
            # 首次解析时获取第一条 Timing 行作为 sim_start
            if sim_start is None:
                first_out = _read_wrf_timing_line(exe, wrf_run_dir, first=True)
                fm = re.search(_timing_re, first_out) if first_out else None
                if fm:
                    sim_start = datetime.strptime(fm.group(1), "%Y-%m-%d_%H:%M:%S")

            # 获取最新 Timing 行
            tail_out = _read_wrf_timing_line(exe, wrf_run_dir, first=False)
            tm = re.search(_timing_re, tail_out) if tail_out else None
            if tm and sim_start:
                current_ts = datetime.strptime(tm.group(1), "%Y-%m-%d_%H:%M:%S")
                elapsed_sim = (current_ts - sim_start).total_seconds()
                percent = min(99.0, max(0.0, elapsed_sim / total_seconds * 100))
                eta = int(elapsed_wall / (percent / 100) * (1 - percent / 100)) if percent > 1 else 0
                current_time_str = current_ts.strftime("%Y-%m-%d_%H:%M:%S")
                sim_start_str = sim_start.strftime("%Y-%m-%d_%H:%M:%S")
                has_timing_progress = True
        if not has_timing_progress and expected_output_count > 0 and c > 0:
            percent = min(95.0, max(1.0, c / expected_output_count * 100))
        last_seen_percent = percent

        # 4 小时是“无进展”上限，不是整次 WRF 运行时长上限。只要 timing
        # 或 wrfout 数量继续前进，就允许长时模拟保持监控。
        if c > last_output_count or (
            current_time_str and current_time_str != last_sim_time
        ):
            last_progress_at = time.time()
        last_output_count = max(last_output_count, c)
        if current_time_str:
            last_sim_time = current_time_str

        # 始终发射进度事件（即使无 RSL 数据，也有 elapsed 时间）
        _emit_event("wrf_progress", {
            "percent": round(percent, 1),
            "current_time": current_time_str,
            "sim_start": sim_start_str,
            "elapsed": elapsed_wall,
            "eta": eta,
            "outputs": c,
            "expected_outputs": expected_output_count,
        })
        now = time.time()
        if percent - last_log_percent >= 5.0 or now - last_log_at >= 60.0:
            _software_progress_log(
                "WRF",
                percent,
                sim_time=current_time_str,
                elapsed=elapsed_wall,
                eta=eta,
                status="running",
                outputs=c,
                expected_outputs=expected_output_count or None,
            )
            last_log_percent = percent
            last_log_at = now

        # 自适应间隔
        if not has_timing_progress:
            current_interval = 60
        elif percent >= 80:
            current_interval = 120
        elif percent >= 20:
            current_interval = 300
        else:
            current_interval = 120

        now = time.time()
        if _wrf_monitor_stalled(now, last_progress_at, timeout):
            completion = _wrf_completion_evidence(
                exe,
                wrf_run_dir,
                c,
                expected_output_count,
            )
            if completion["complete"]:
                _software_progress_log("WRF", 100.0, status="done", outputs=c)
                return c, ""
            error = (
                f"WRF monitoring stalled for {timeout} seconds without new "
                f"timing or output: {completion['reason']}"
            )
            _emit_event("wrf_progress", {"percent": -1, "error": error})
            _software_progress_log(
                "WRF", last_seen_percent, status="failed", error=error
            )
            return -1, error

        time.sleep(current_interval)


def _wrf_completion_evidence(
    exe,
    wrf_run_dir: str,
    output_count: int,
    expected_output_count: int,
) -> dict[str, Any]:
    """用正常结束标志和预期输出数量共同判断 WRF 是否完成。"""
    if not wrf_run_dir:
        return {
            "complete": output_count > 0,
            "reason": "WRF 运行目录未知，无法读取完成证据",
        }
    quoted_dir = shlex.quote(wrf_run_dir)
    _, marker_out, _ = exe.execute(
        "grep -h -m1 'SUCCESS COMPLETE WRF' "
        f"{quoted_dir}/rsl.out.0000 {quoted_dir}/rsl.error.0000 "
        f"{quoted_dir}/wrf_stdout.log 2>/dev/null || true"
    )
    marker_found = "SUCCESS COMPLETE WRF" in (marker_out or "")
    count_complete = (
        output_count >= expected_output_count
        if expected_output_count > 0
        else output_count > 0
    )
    if marker_found and count_complete:
        return {"complete": True, "reason": ""}

    reasons = []
    if not marker_found:
        reasons.append("未找到 SUCCESS COMPLETE WRF")
    if not count_complete:
        reasons.append(
            f"wrfout 数量不足：actual={output_count}, expected={expected_output_count}"
        )
    return {"complete": False, "reason": "；".join(reasons)}


def _read_wrf_timing_line(exe, wrf_run_dir: str, *, first: bool) -> str:
    """从 rsl.out 和 rsl.error 中读取 WRF timing 行。"""
    selector = "head -1" if first else "tail -1"
    quoted_dir = shlex.quote(wrf_run_dir)
    command = (
        "cat "
        f"{quoted_dir}/rsl.out.0000 {quoted_dir}/rsl.error.0000 "
        "2>/dev/null | grep 'Timing for main' | "
        f"{selector}"
    )
    _, output, _ = exe.execute(command)
    return (output or "").strip()


def _estimate_wrf_output_plan(
    exe,
    wrf_run_dir: str,
    total_seconds: int,
) -> dict[str, Any]:
    """根据 namelist.input 粗略估算本次 WRF 应产生多少 wrfout。"""
    if not wrf_run_dir or total_seconds <= 0:
        return {"expected_output_count": 0}
    quoted_path = shlex.quote(f"{wrf_run_dir}/namelist.input")
    _, text, _ = exe.execute(
        "grep -E '^[[:space:]]*(max_dom|history_interval)[[:space:]]*=' "
        f"{quoted_path} 2>/dev/null"
    )
    max_dom = _namelist_line_first_int(text, "max_dom") or 1
    history_intervals = _namelist_line_ints(text, "history_interval")
    if not history_intervals:
        history_intervals = [60]
    history_intervals = [
        value if value > 0 else 60
        for value in history_intervals[:max_dom]
    ]
    if len(history_intervals) < max_dom:
        history_intervals.extend([history_intervals[-1]] * (max_dom - len(history_intervals)))
    if any(value <= 0 for value in history_intervals):
        return {"expected_output_count": 0}
    total_minutes = max(0, int(total_seconds // 60))
    outputs_by_domain = [
        max(1, int(total_minutes // interval_minutes) + 1)
        for interval_minutes in history_intervals
    ]
    return {
        "expected_output_count": max(1, sum(outputs_by_domain)),
        "max_dom": max_dom,
        "history_interval_minutes": history_intervals,
        "expected_outputs_by_domain": outputs_by_domain,
    }


def _namelist_line_first_int(text: str, key: str) -> int | None:
    """从简单 namelist 行中读取第一个整数值。"""
    match = re.search(
        rf"(?im)^\s*{re.escape(key)}\s*=\s*([^/\n]+)",
        text or "",
    )
    if not match:
        return None
    value = re.search(r"-?\d+", match.group(1))
    return int(value.group(0)) if value else None


def _namelist_line_ints(text: str, key: str) -> list[int]:
    """从简单 namelist 行中读取所有整数值。"""
    match = re.search(
        rf"(?im)^\s*{re.escape(key)}\s*=\s*([^/\n]+)",
        text or "",
    )
    if not match:
        return []
    return [int(value) for value in re.findall(r"-?\d+", match.group(1))]


def _detect_domains(exe, pattern):
    _, out, _ = exe.execute(f"ls {pattern} 2>/dev/null")
    ds = []
    for m in re.finditer(r'wrfout_d0(\d)', out):
        d = int(m.group(1))
        if d not in ds: ds.append(d)
    return sorted(ds)


def _mock(case_id):
    return ServiceResult.succeeded(
        message="Mock WRF: WPS(16) + WRF(4,d[1-4])",
        data={"wps": {"submitted": False, "met_em_count": 16, "wps_dir": "/mock/wps"},
              "wrf": {"submitted": False, "wrfout_count": 4, "wrfout_domains": [1, 2, 3, 4], "wrf_run_dir": "/mock/wrf"},
              "monitor_hint": "", "artifacts": [f"art_wps_{case_id}", f"art_wrfout_{case_id}"]},
        artifacts=[f"art_wps_{case_id}", f"art_wrfout_{case_id}"])
