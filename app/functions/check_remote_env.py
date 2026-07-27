"""check_remote_env — 预检远程服务器的 WRF 运行环境。

在生成 namelist 前调用，确保 AI 了解远程环境后再做决策。
检查项：ERA5 数据、VTable、WPS/WRF 可执行文件、磁盘空间、环境变量。
"""

from __future__ import annotations

import datetime as _dt
from pathlib import Path


def check_remote_env() -> dict:
    """检查远程 WRF 环境，返回结构化 JSON。

    Returns:
        {"status": "ok", "check_items": {...}, "summary": "..."}
        或 {"status": "error", "message": "..."}
    """
    try:
        exe, srv = _connect()
    except Exception as e:
        return {"status": "error", "message": f"SSH 连接失败: {e}"}

    result: dict = {}
    era5_dir = getattr(srv.paths, "era5_dir", "/home/user/Build_WRF/data/ERA5")
    wps_dir = getattr(srv.paths, "wps_dir", "/home/user/Build_WRF/WPS")
    wrf_run = getattr(srv.paths, "wrf_run_dir", "/home/user/Build_WRF/WRF/test/em_real")

    # ── 1. ERA5 数据文件 + 带超时的 CDO 操作（仅采样 3 个文件） ──
    _, files_out, _ = exe.execute(f"ls -lh {era5_dir}/ 2>/dev/null")
    grib_files = [l for l in files_out.split("\n") if l.strip() and ".grib" in l.lower()]
    era5_info = {
        "dir": era5_dir,
        "total_files": len(grib_files),
        "file_list": grib_files[:20],  # 只保留前 20 个文件名
    }

    if grib_files:
        first = grib_files[0].split()[-1]
        full_path = f"{era5_dir}/{first}"

        # grib_ls 信息（超时 15s）
        ec, grib_out, _ = exe.execute(
            f"grib_ls -p date,level,lat,lon,ltype {full_path} 2>/dev/null | head -20",
            timeout=15,
        )
        era5_info["grib_info"] = grib_out.strip() if ec == 0 and grib_out.strip() else "grib_ls 不可用"

        # CDO 操作：带超时，只采样前 3 个文件
        _, cnt_out, _ = exe.execute(
            f"cdo -ntime {full_path} 2>/dev/null || echo N/A",
            timeout=30,
        )
        era5_info["num_times"] = cnt_out.strip()

        # 层数检测：只检查前 3 个文件而不是全部
        era5_info["num_metgrid_levels"] = _detect_levels(exe, era5_dir, grib_files)

        # 时间间隔检测
        _, ts_out, _ = exe.execute(
            f"cdo showtimestamp {full_path} 2>/dev/null | head -5",
            timeout=15,
        )
        era5_info["detected_interval_seconds"] = _detect_interval(ts_out.strip())

    result["era5_data"] = era5_info
    result["software"] = _detect_software_versions(exe, wps_dir, wrf_run)
    result["paths"] = {
        "wps_dir": wps_dir,
        "wrf_run_dir": wrf_run,
        "era5_dir": era5_dir,
        "geog_data_path": getattr(srv.paths, "wps_geog_dir", ""),
    }

    # ── 2-6. VTable + WPS + WRF + 磁盘 + 环境变量（合并为 2 次调用） ──

    # 第 1 批：VTable + WPS 可执行文件 + WRF 可执行文件
    batch1 = (
        f"echo '===VTable===' && "
        f"ls -la {wps_dir}/Vtable 2>/dev/null; "
        f"echo '===VTableList===' && "
        f"ls {wps_dir}/ungrib/Variable_Tables/Vtable* 2>/dev/null || echo 'no Vtable dir'; "
        f"echo '===WPS===' && "
        f"for b in geogrid.exe ungrib.exe metgrid.exe; do "
        f"  test -x {wps_dir}/$b && echo \"$b OK\" || echo \"$b MISSING\"; "
        f"done; "
        f"echo '===WRF===' && "
        f"for f in wrf.exe real.exe; do "
        f"  test -f {wrf_run}/$f && echo \"$f OK\" || echo \"$f MISSING\"; "
        f"done; "
        f"echo '===Namelist===' && "
        f"ls -t {wrf_run}/namelist.input 2>/dev/null | head -1 && "
        f"head -30 {wrf_run}/namelist.input 2>/dev/null || echo 'no namelist.input'"
    )
    _, batch1_out, _ = exe.execute(batch1, timeout=15)
    _parse_batch1(result, batch1_out, wps_dir, wrf_run)

    # 第 2 批：磁盘 + 环境变量
    batch2 = (
        f"echo '===Disk===' && "
        f"df -h /home 2>/dev/null | tail -1; "
        f"echo '===Env===' && "
        f"echo \"LD:$LD_LIBRARY_PATH\"; "
        f"echo \"PATH:$PATH\""
    )
    _, batch2_out, _ = exe.execute(batch2, timeout=10)
    _parse_batch2(result, batch2_out)

    # ── 摘要 ──
    summary_parts = []
    summary_parts.append(f"ERA5: {result['era5_data']['total_files']} files")
    versions = result.get("software", {})
    summary_parts.append(
        f"WRF={versions.get('wrf_version', 'unknown')}, "
        f"WPS={versions.get('wps_version', 'unknown')}"
    )
    if result['era5_data'].get('detected_interval_seconds'):
        inv = result['era5_data']['detected_interval_seconds']
        summary_parts.append(f"interval={inv}s ({inv//3600}h)")
    if result['era5_data'].get('num_metgrid_levels', 'N/A') != 'N/A':
        summary_parts.append(f"{result['era5_data']['num_metgrid_levels']} levels")
    v_cur = result.get("vtable", {}).get("current", "")
    v_ok = "Vtable" in v_cur
    summary_parts.append(f"VTable: {'OK' if v_ok else 'MISSING'}")
    wps_ok = all(v == "OK" for v in result.get("wps_executables", {}).values())
    summary_parts.append(f"WPS: {'OK' if wps_ok else 'INCOMPLETE'}")
    wrf_ok = "MISSING" not in str(result.get("wrf_run_dir", {}).values())
    summary_parts.append(f"WRF: {'OK' if wrf_ok else 'INCOMPLETE'}")

    return {
        "status": "ok",
        "check_items": result,
        "summary": " | ".join(summary_parts),
    }


def _connect() -> tuple:
    """从 user_config.yaml 读取配置，建立 Paramiko SSH 长连接。

    复用 provider_wrf._connect 的相同逻辑。
    """
    from app.services.ssh_skill_client import get_shared_client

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
    wrf_cfg = raw.get("wrf", {})
    data_cfg = raw.get("data", {})
    wrf_home = wrf_cfg.get("home", "/home/user/Build_WRF")
    wps_sub = wrf_cfg.get("wps_dir", "WPS")
    wrf_run_sub = wrf_cfg.get("wrf_run_dir", "WRF/test/em_real")

    ssh_alias = server_cfg.get("ssh_alias", "wrf-server")
    exe = get_shared_client(ssh_alias)
    nc_lib = f"{wrf_home}/LIBRARIES/netcdf/lib"
    mp_bin = f"{wrf_home}/LIBRARIES/mpich/bin"
    exe._env = f"export LD_LIBRARY_PATH={nc_lib}:$LD_LIBRARY_PATH && export PATH={mp_bin}:$PATH && "

    class _Srv:
        pass
    srv = _Srv()
    srv.paths = _Srv()
    srv.paths.wps_dir = f"{wrf_home}/{wps_sub}"
    srv.paths.wrf_run_dir = f"{wrf_home}/{wrf_run_sub}"
    srv.paths.era5_dir = data_cfg.get("remote_path", f"{wrf_home}/data/ERA5")
    srv.paths.wps_geog_dir = wrf_cfg.get("wps_geog_dir", "")
    return exe, srv


def _detect_software_versions(exe, wps_dir: str, wrf_run: str) -> dict:
    """读取远程源码仓库标签，作为 namelist 参数版本判断的依据。"""
    command = (
        "echo '===WPS_VERSION==='; "
        f"git -C '{wps_dir}' describe --tags --always 2>/dev/null || echo unknown; "
        "echo '===WRF_VERSION==='; "
        f"git -C '{wrf_run}/../..' describe --tags --always 2>/dev/null || echo unknown"
    )
    _, output, _ = exe.execute(command, timeout=15)
    versions = {"wps_version": "unknown", "wrf_version": "unknown"}
    section = ""
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if line == "===WPS_VERSION===":
            section = "wps_version"
        elif line == "===WRF_VERSION===":
            section = "wrf_version"
        elif section and line:
            versions[section] = line
            section = ""
    return versions


def _detect_levels(exe, era5_dir: str, grib_files: list[str]) -> str:
    """检测 GRIB 数据层数：只采样前 3 个文件（ERA5 同源数据层数一致）。

    注意：( ) 分组保证 | pipeline 对全部 CDO 输出生效。
    """
    sample = grib_files[:3]
    if not sample:
        return "N/A"
    cmds = [f"cdo -nlevel {era5_dir}/{g.split()[-1]} 2>/dev/null" for g in sample]
    script = "( " + "; ".join(cmds) + " ) 2>/dev/null | grep -E '^[0-9]+$' | sort -n | tail -1 || echo N/A"
    _, lev_out, _ = exe.execute(script, timeout=30)
    return lev_out.strip()


def _detect_interval(ts_out: str) -> int | None:
    """从 CDO showtimestamp 输出中检测时间间隔（秒）。"""
    parts = ts_out.strip().split()
    if len(parts) < 2:
        return None
    try:
        t0 = _dt.datetime.strptime(parts[0].strip().strip('"').strip("'"), "%Y-%m-%dT%H:%M:%S")
        t1 = _dt.datetime.strptime(parts[1].strip().strip('"').strip("'"), "%Y-%m-%dT%H:%M:%S")
        return int((t1 - t0).total_seconds())
    except (ValueError, IndexError):
        return None


def _parse_batch1(result: dict, output: str, wps_dir: str, wrf_run: str):
    """解析第 1 批命令输出: VTable + WPS + WRF + Namelist。"""
    sections = output.split("===")
    current_section = ""
    for block in sections:
        block = block.strip()
        if block == "VTable":
            current_section = "vtable"
        elif block == "VTableList":
            current_section = "vtable_list"
        elif block == "WPS":
            current_section = "wps"
        elif block == "WRF":
            current_section = "wrf"
        elif block == "Namelist":
            current_section = "namelist"
        elif current_section == "vtable":
            result["vtable"] = {"current": block}
        elif current_section == "vtable_list":
            result.setdefault("vtable", {})["available"] = [
                l.strip() for l in block.split("\n") if l.strip()
            ]
        elif current_section == "wps":
            wps_exes = {}
            for line in block.split("\n"):
                line = line.strip()
                if "OK" in line or "MISSING" in line:
                    name, _, status = line.partition(" ")
                    wps_exes[name] = status.strip()
            result["wps_executables"] = wps_exes
        elif current_section == "wrf":
            wrf_exes = {}
            for line in block.split("\n"):
                line = line.strip()
                if "OK" in line or "MISSING" in line:
                    name, _, status = line.partition(" ")
                    wrf_exes[name] = status.strip()
            result["wrf_run_dir"] = wrf_exes
        elif current_section == "namelist":
            result["existing_namelist"] = block if block.strip() else "no namelist.input"


def _parse_batch2(result: dict, output: str):
    """解析第 2 批命令输出: 磁盘 + 环境变量。"""
    sections = output.split("===")
    current_section = ""
    for block in sections:
        block = block.strip()
        if block == "Disk":
            current_section = "disk"
        elif block == "Env":
            current_section = "env"
        elif current_section == "disk":
            result["disk_space"] = block.split("\n")[0].strip() if block else "N/A"
        elif current_section == "env":
            ld = ""
            path = ""
            for line in block.split("\n"):
                line = line.strip()
                if line.startswith("LD:"):
                    ld = line[3:].strip()
                elif line.startswith("PATH:"):
                    path = line[5:].strip()
            result["environment"] = {
                "LD_LIBRARY_PATH": ld,
                "PATH": path,
            }
