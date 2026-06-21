"""provider_wrf — WPS + WRF standalone function.

V2: All paths from remote_servers.local.json (wrf_environment section).
    MPI ranks computed from grid size, not hardcoded.
"""

from __future__ import annotations

import json
import re
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from agent.events import emit as _emit_event
from app.core.errors import ErrorCodes, ServiceError
from app.core.result import ServiceResult


def provider_wrf(case_id: str, mode: str = "reuse", trial_index: int | None = None,
                 config_dir: str = "") -> ServiceResult:
    """Execute WPS + WRF. Returns artifact details or failure.

    If trial_index is set and mode='real', WRF output is archived to
    wrf_run_dir/trials/{case_id}/trial_{trial_index:03d}/ for project isolation.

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
        wrf_run = env["wrf_run_dir"]
        ref_dir = env["reference_wrf_dir"]

        phases: dict = {}

        # WPS must use the namelist generated for this trial, not a stale remote file.
        if mode == "real" and config_dir:
            local_wps_namelist = Path(config_dir) / "namelist.wps"
            if local_wps_namelist.exists():
                if not exe.upload_file(local_wps_namelist, f"{wps_dir}/namelist.wps"):
                    return ServiceResult.failed(
                        ServiceError(
                            code=ErrorCodes.PROVIDER_RUN_FAILED,
                            message="failed to upload namelist.wps before WPS",
                            recoverable=False,
                        )
                    )

        # ── WPS ──
        submitted_wps = False
        if mode == "real":
            exe.execute(f"rm -f {wps_dir}/met_em.d0* {wps_dir}/GRIBFILE.* 2>/dev/null; true")
            # Copy all ERA5 grib files to temp dir, link once (avoids link_grib.csh overwrite)
            era5_dir = env.get("era5_dir", "/home/zuofengtao/Build_WRF/data/ERA5")
            exe.execute(f"rm -rf /tmp/era5_wps && mkdir -p /tmp/era5_wps && cp {era5_dir}/*.grib /tmp/era5_wps/")
            exe.execute(f"cd {wps_dir} && ./link_grib.csh /tmp/era5_wps/")
            # 设置 VTable（指向与数据源匹配的变量表）
            vtable = env.get("vtable", f"{wps_dir}/ungrib/Variable_Tables/Vtable.ERA-interim.pl")
            exe.execute(f"cd {wps_dir} && ln -sf {vtable} Vtable 2>/dev/null; true")
            # Run each WPS binary separately with output capture
            for step, cmd in [("geogrid", "./geogrid.exe"), ("ungrib", "./ungrib.exe"), ("metgrid", "./metgrid.exe")]:
                ec, out, _ = exe.execute(f"cd {wps_dir} && {cmd} 2>&1", timeout=3600)
                phases[step] = {"ec": ec, "output_tail": out[-3000:] if out else ""}
                if ec != 0:
                    tail = out[-2000:] if out else ""
                    err = ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message=f"WPS {step} failed", recoverable=False, log_tail=[tail])
                    return ServiceResult.failed(error=err, data={"phases": phases})
            submitted_wps = True

        met_em_count = _count_files(exe, f"{wps_dir}/met_em.d0*")
        if met_em_count == 0:
            return ServiceResult.failed(ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message="WPS: no met_em files", recoverable=False))

        # OBS_DOMAIN depends on the met_em files produced for this exact run.
        if mode == "real" and config_dir:
            prep_result = _prepare_fdda_inputs(exe, wps_dir, Path(config_dir))
            phases["fdda_prepare"] = prep_result
            if prep_result.get("status") == "failed":
                return ServiceResult.failed(
                    ServiceError(
                        code=ErrorCodes.PROVIDER_RUN_FAILED,
                        message=f"FDDA preparation failed: {prep_result.get('error', 'unknown error')}",
                        recoverable=False,
                    ),
                    data={"phases": phases},
                )

        # ── WRF env init ──
        if mode == "real":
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

            # Ensure CAMtr symlink and run/ data files
            camtr = env.get("camtr_source", f"{ref_dir}/run/CAMtr_volume_mixing_ratio.SSP245")
            exe.execute(f"test -e {wrf_run}/CAMtr_volume_mixing_ratio || ln -sf {camtr} {wrf_run}/CAMtr_volume_mixing_ratio 2>/dev/null; true")
            rr = f"{ref_dir}/run"
            exe.execute(f"cd {wrf_run}/../run 2>/dev/null && for f in {rr}/*.TBL {rr}/*.formatted {rr}/*.bin {rr}/*.asc* {rr}/*_DATA* {rr}/CAMtr* {rr}/*.DBL; do bn=$(basename $f); test -e $bn || ln -sf $f $bn 2>/dev/null; done; true")

        # ── WRF ──
        wpat = f"{wrf_run}/wrfout_d0*"
        submitted_wrf = False

        if mode == "real":
            exe.execute(f"rm -f {wpat} 2>/dev/null; true")
            exe.execute(f"ln -sf {env['wrf_binary']} {wrf_run}/wrf.exe 2>/dev/null; true")
            exe.execute(f"ln -sf {env['real_binary']} {wrf_run}/real.exe 2>/dev/null; true")
            exe.execute(f"ln -sf {wps_dir}/met_em.d0* {wrf_run}/ 2>/dev/null; true")

            # real.exe — capture output, check wrfinput not exit code
            _, out_real, _ = exe.execute(f"cd {wrf_run} && rm -f wrfinput_d0* wrfbdy_d0* 2>/dev/null && ./real.exe 2>&1; true", timeout=3600)
            phases["real"] = {"output_tail": out_real[-3000:] if out_real else ""}
            time.sleep(3)
            _, out, _ = exe.execute(f"test -f {wrf_run}/wrfinput_d01 && echo OK || echo MISSING")
            if "MISSING" in out:
                return ServiceResult.failed(ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message="WRF real.exe failed to produce wrfinput", recoverable=False))

            # Dynamic MPI ranks from grid size on innermost domain
            _, dom_out, _ = exe.execute(f"ls {wps_dir}/met_em.d0* 2>/dev/null | head -1")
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

            count, _ = _poll(exe, wpat, pid_cmd="pgrep -f 'mpirun.*wrf.exe'",
                             wrf_run_dir=wrf_run, total_seconds=total_seconds)
            if count < 0:
                _, rsl_tail, _ = exe.execute(f"tail -80 {wrf_run}/rsl.error.0000 2>/dev/null")
                phases["wrf"] = {"status": "crashed", "rsl_tail": rsl_tail[-3000:] if rsl_tail else ""}
                err = ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message="WRF job crashed (MPI abort)", recoverable=False, log_tail=[rsl_tail[-2000:] if rsl_tail else ""])
                return ServiceResult.failed(error=err, data={"phases": phases})

            fdda_check = _verify_fdda_ingestion(exe, wrf_run, config_dir)
            phases["fdda_verify"] = fdda_check
            if fdda_check.get("enabled") and not fdda_check.get("verified"):
                return ServiceResult.failed(
                    ServiceError(
                        code=ErrorCodes.PROVIDER_RUN_FAILED,
                        message=f"FDDA verification failed: {fdda_check.get('error')}",
                        recoverable=False,
                    ),
                    data={"phases": phases},
                )
        else:
            count = _count_files(exe, wpat)

        if count == 0 and not submitted_wrf:
            return ServiceResult.failed(ServiceError(code=ErrorCodes.PROVIDER_RUN_FAILED, message="WRF: no wrfout files", recoverable=False))

        domains = _detect_domains(exe, wpat)
        monitor = f"ssh {srv.connection.username}@{srv.connection.host} 'tail -f {wrf_run}/rsl.error.0000'" if submitted_wrf else ""

        # Archive output to trial subdirectory
        trial_archive = ""
        wrfout_files: list[str] = []
        if trial_index is not None and mode == "real":
            # case_id 为空时使用旧路径，避免创建 trials//trial_{index} 导致下游找不到
            if not case_id:
                trial_dir = f"{wrf_run}/trial_{trial_index:03d}"
            else:
                trial_dir = f"{wrf_run}/trials/{case_id}/trial_{trial_index:03d}"
            exe.execute(f"mkdir -p {trial_dir}")
            exe.execute(f"mv {wpat} {trial_dir}/ 2>/dev/null; true")
            exe.execute(f"mv {wrf_run}/rsl.error.* {trial_dir}/ 2>/dev/null; true")
            exe.execute(f"mv {wrf_run}/rsl.out.* {trial_dir}/ 2>/dev/null; true")
            exe.execute(f"cp {wrf_run}/wrf_stdout.log {trial_dir}/ 2>/dev/null; true")
            exe.execute(f"cp {wrf_run}/namelist.input {trial_dir}/ 2>/dev/null; true")
            trial_archive = trial_dir
            # List archived files
            _, fout, _ = exe.execute(f"ls {trial_dir}/wrfout_d0* 2>/dev/null")
            wrfout_files = [f.strip() for f in fout.split("\n") if f.strip()]

        return ServiceResult.succeeded(
            message=f"WRF: WPS({met_em_count}) + WRF({count}, d{domains}, mpi={mpi if submitted_wrf else 'N/A'})",
            data={"phases": phases,
                  "wps": {"submitted": submitted_wps, "met_em_count": met_em_count, "wps_dir": wps_dir},
                  "wrf": {"submitted": submitted_wrf, "wrfout_count": count, "wrfout_domains": domains,
                          "wrf_run_dir": wrf_run, "trial_archive": trial_archive,
                          "wrfout_files": wrfout_files},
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
    wrf_home = wrf_cfg.get("home", "/home/zuofengtao/Build_WRF")
    wps_sub = wrf_cfg.get("wps_dir", "WPS")
    wrf_run_sub = wrf_cfg.get("wrf_run_dir", "WRF/test/em_real")
    wrf_exe_sub = wrf_cfg.get("wrf_exe_dir", "WRF/test/em_real")

    nc_lib = f"{wrf_home}/LIBRARIES/netcdf/lib"
    mp_bin = f"{wrf_home}/LIBRARIES/mpich/bin"

    ssh_alias = server_cfg.get("ssh_alias", "wrf-server")
    exe = get_shared_client(ssh_alias)
    exe._env = f"export LD_LIBRARY_PATH={nc_lib}:$LD_LIBRARY_PATH && export PATH={mp_bin}:$PATH && "

    # 返回简易 srv 对象
    class _Srv:
        pass
    srv = _Srv()
    srv.connection = _Srv()
    srv.connection.username = server_cfg.get("username", "zuofengtao")
    srv.connection.host = server_cfg.get("host", "10.130.2.13")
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
        "wps_dir": getattr(p, "wps_dir", "/home/zuofengtao/Build_WRF/WPS"),
        "wrf_run_dir": getattr(p, "wrf_run_dir", "/home/zuofengtao/Build_WRF/WRF/test/em_real"),
        "wrf_binary": getattr(p, "wrf_binary", "/home/zuofengtao/Build_WRF/WRF/main/wrf.exe"),
        "real_binary": getattr(p, "real_binary", "/home/zuofengtao/Build_WRF/WRF/main/real.exe"),
        "era5_dir": getattr(p, "era5_dir", "/home/zuofengtao/Build_WRF/data/ERA5"),
        "reference_wrf_dir": we.get("reference_wrf_dir", "/home/zuofengtao/Build_WRF/WRF"),
        "camtr_source": we.get("camtr_source", ""),
        "mpi_ranks_per_10k_cells": we.get("mpi_ranks_per_10k_cells", 1),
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


def _count_files(exe, pattern: str) -> int:
    _, out, _ = exe.execute(f"ls {pattern} 2>/dev/null | wc -l")
    return int(out.strip()) if out.strip().isdigit() else 0


def _parse_active_obs_domains(namelist_text: str) -> list[int]:
    match = re.search(r"obs_nudge_opt\s*=\s*([^/\n]+)", namelist_text, re.IGNORECASE)
    if not match:
        return []
    values = re.findall(r"[-+]?\d+", match.group(1))
    return [index for index, value in enumerate(values, 1) if int(value) != 0]


def _safe_local_filename(name: str) -> str:
    """Return a filename safe for Windows local temp paths."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)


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

    with tempfile.TemporaryDirectory(prefix="wpagent_met_em_") as temp_dir:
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
                return {
                    "status": "failed",
                    "enabled": True,
                    "error": f"failed to download {remote_met} to {local_met}",
                }

            from agent.tools.obsgrid_tools import _handle_prepare_radar_obsgrid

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
        return {"enabled": False, "verified": True}
    domains = _parse_active_obs_domains(namelist.read_text(encoding="utf-8"))
    if not domains:
        return {"enabled": False, "verified": True}

    _, output, _ = exe.execute(
        f"grep -hE 'NSTA[[:space:]]*=|IN4DOB|ERROB|NUDOB' "
        f"{wrf_run}/rsl.out.0000 {wrf_run}/rsl.error.0000 2>/dev/null | tail -200"
    )
    counts = [int(value) for value in re.findall(r"NSTA\s*=\s*(\d+)", output or "")]
    max_count = max(counts, default=0)
    if max_count <= 0:
        return {
            "enabled": True,
            "verified": False,
            "domains": domains,
            "observations_read": max_count,
            "error": "WRF log does not confirm any FDDA observations were ingested",
            "log_tail": (output or "")[-2000:],
        }
    return {
        "enabled": True,
        "verified": True,
        "domains": domains,
        "observations_read": max_count,
        "log_tail": (output or "")[-2000:],
    }


def _poll(exe, pattern, pid_cmd="", timeout=14400, interval=30,
          wrf_run_dir="", total_seconds=0):
    """轮询等待 wrfout 文件生成，可选解析 RSL 日志上报进度。

    Args:
        exe: SSH 客户端
        pattern: wrfout 文件 glob 模式
        pid_cmd: 检查进程存活的命令
        timeout: 超时秒数
        interval: 初始轮询间隔
        wrf_run_dir: WRF 运行目录（用于读取 RSL 日志）
        total_seconds: 模拟总时长秒数（用于计算进度百分比）
    """
    deadline = time.time() + timeout
    dead = 0
    sim_start = None     # 首次 Timing for main 的解析时间
    poll_start = time.time()
    current_interval = interval
    _timing_re = r"Timing for main: time (\d{4}-\d{2}-\d{2}_\d{2}:\d{2}:\d{2}) on domain (\d+)"

    while time.time() < deadline:
        # a) 检查 wrfout 文件
        c = _count_files(exe, pattern)

        # b) 进程保活检查
        if pid_cmd:
            ec2, out2, _ = exe.execute(pid_cmd)
            if ec2 or not out2.strip():
                dead += 1
                if dead >= 2:
                    if c > 0:
                        _emit_event("wrf_progress", {"percent": 100, "done": True})
                        return c, ""
                    _emit_event("wrf_progress", {"percent": -1, "error": "process dead"})
                    return -1, f"process dead: {pid_cmd}"
            else:
                dead = 0

        # c) 进度解析（始终发射事件，至少包含已用时间）
        elapsed_wall = int(time.time() - poll_start)
        percent = 0.0
        current_time_str = ""
        sim_start_str = ""
        eta = 0

        if wrf_run_dir and total_seconds > 0:
            # 首次解析时获取第一条 Timing 行作为 sim_start
            if sim_start is None:
                _, first_out, _ = exe.execute(
                    f"grep -m1 'Timing for main' {wrf_run_dir}/rsl.error.0000 2>/dev/null"
                )
                fm = re.search(_timing_re, first_out) if first_out else None
                if fm:
                    sim_start = datetime.strptime(fm.group(1), "%Y-%m-%d_%H:%M:%S")

            # 获取最新 Timing 行
            _, tail_out, _ = exe.execute(
                f"grep 'Timing for main' {wrf_run_dir}/rsl.error.0000 2>/dev/null | tail -1"
            )
            tm = re.search(_timing_re, tail_out) if tail_out else None
            if tm and sim_start:
                current_ts = datetime.strptime(tm.group(1), "%Y-%m-%d_%H:%M:%S")
                elapsed_sim = (current_ts - sim_start).total_seconds()
                percent = min(99.0, max(0.0, elapsed_sim / total_seconds * 100))
                eta = int(elapsed_wall / (percent / 100) * (1 - percent / 100)) if percent > 1 else 0
                current_time_str = current_ts.strftime("%Y-%m-%d_%H:%M:%S")
                sim_start_str = sim_start.strftime("%Y-%m-%d_%H:%M:%S")

        # 始终发射进度事件（即使无 RSL 数据，也有 elapsed 时间）
        _emit_event("wrf_progress", {
            "percent": round(percent, 1),
            "current_time": current_time_str,
            "sim_start": sim_start_str,
            "elapsed": elapsed_wall,
            "eta": eta,
        })

        # 自适应间隔
        if percent >= 70:
            current_interval = 10
        elif percent >= 30:
            current_interval = 20
        elif total_seconds > 0:
            current_interval = 30
        else:
            current_interval = 60  # 无 RSL timing，降频轮询

        time.sleep(current_interval)

    return _count_files(exe, pattern), ""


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
