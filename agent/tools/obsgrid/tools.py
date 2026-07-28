"""将 WPAgent 风廓线中间文件转换为 WRF OBS_DOMAIN 格式。

工具:
  prepare_radar_obsgrid: 读取风廓线 + met_em 气压插值 → OBS_DOMAIN 文件

WPS v4+ 移除了 obsgrid.exe，此工具为其 Python 替代。
输出文件直接放置在 WRF 运行目录供 fddaobs 读取。
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from agno.tools import tool
from agent.output import log_tool, info, warn, detail

_V4_ROOT = Path(__file__).resolve().parents[3]


def _parse_little_r_reports(path: Path) -> list[dict]:
    """解析 little_r FM-35 文件，返回各时次报告列表。

    返回格式:
        [{
            "lat": float,
            "lon": float,
            "elevation": float,
            "levels": [{"pressure_hpa": ..., "height_msl": ..., ...}, ...]
        }, ...]
    """
    text = path.read_text(encoding="utf-8")
    reports = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        # Look for header separator
        if lines[i].startswith("---"):
            # Read header: FILE: xxx STATION: xxx TIME: xxx
            if i + 3 >= len(lines):
                break
            header_line = lines[i + 1]
            time_match = re.search(r"TIME:\s*(\S+)", header_line)
            if not time_match:
                i += 1
                continue
            station_match = re.search(r"STATION:\s*(.*?)\s+TIME:", header_line)
            station_id = station_match.group(1).strip() if station_match else "CDWL"
            timestamp = datetime.strptime(time_match.group(1), "%Y-%m-%d_%H:%M:%S")

            # The writer places a second separator before the location line.
            loc_line = lines[i + 3].strip()
            parts = loc_line.split()
            if len(parts) < 4:
                i += 1
                continue
            lat = float(parts[0])
            lon = float(parts[1])
            elevation = float(parts[2])
            num_levels = int(parts[3])

            # Read data lines
            levels = []
            for j in range(num_levels):
                data_idx = i + 4 + j
                if data_idx >= len(lines):
                    break
                data_line = lines[data_idx]
                lev = _parse_little_r_data_line(data_line)
                if lev:
                    levels.append(lev)

            reports.append({
                "station_id": station_id,
                "lat": lat,
                "lon": lon,
                "elevation": elevation,
                "timestamp": timestamp,
                "levels": levels,
            })
            i += 4 + num_levels
        else:
            i += 1
    return reports


def _parse_little_r_data_line(line: str) -> dict | None:
    """解析 little_r 数据行（16 pairs of source+value）。"""
    if not line.strip():
        return None
    # Each pair is 12 chars (source) + 7 chars (value) = 19 chars
    # 16 pairs = 304 chars
    try:
        pairs = []
        for k in range(16):
            start = k * 19
            if start + 19 > len(line):
                break
            src = line[start:start + 12].strip()
            val_str = line[start + 12:start + 19].strip()
            val = float(val_str) if val_str and val_str != "-888888." else -888888.0
            pairs.append((src, val))

        if len(pairs) < 16:
            return None

        # Extract key fields
        pressure = pairs[0][1]      # pressure
        height = pairs[2][1]        # height
        ws = pairs[8][1]            # wind speed
        wd = pairs[10][1]           # wind direction
        u = pairs[12][1]            # u-component
        v = pairs[14][1]            # v-component

        return {
            "pressure_hpa": pressure,
            "height_msl": height,
            "wind_speed": ws,
            "wind_direction": wd,
            "u": u,
            "v": v,
        }
    except (ValueError, IndexError):
        return None


def _parse_metadata_from_obs_dir(obs_dir: str) -> dict | None:
    """从雷达观测目录读取 metadata JSON。"""
    meta_path = Path(obs_dir) / "radar_metadata.json"
    if meta_path.exists():
        try:
            return json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            return None

    # 也检查上一级
    parent_meta = Path(obs_dir).parent / "radar_metadata.json"
    if parent_meta.exists():
        try:
            return json.loads(parent_meta.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


# ── 工具：prepare_radar_obsgrid ──────────────────────────────────────────


PREPARE_OBSGRID_SCHEMA = {
    "type": "object",
    "properties": {
        "obs_dir": {
            "type": "string",
            "description": "包含 little_r .obs 文件的目录（convert_radar_to_obs 的输出目录）",
        },
        "output_dir": {
            "type": "string",
            "description": "OBS_DOMAIN 文件输出目录（留空则输出到 obs_dir）",
        },
        "domain": {
            "type": "integer",
            "description": "WRF 域编号 (1-4)，指定哪个域进行观测同化。默认 4（最内层）",
        },
        "met_em_dir": {
            "type": "string",
            "description": "met_em 文件目录（必填，用于为每个观测高度插值气压）",
        },
        "qc_wind_max": {
            "type": "number",
            "description": "风速 QC 上限 (m/s)，超过此值的风速标记为无效，默认 50",
        },
        "qc_wind_min": {
            "type": "number",
            "description": "风速 QC 下限 (m/s)，低于此值的风速标记为无效，默认 0.01",
        },
        "qc_snr_min": {
            "type": "number",
            "description": "SNR QC 下限 (dB)，低于此值的观测标记为无效，默认 -10",
        },
    },
    "required": ["obs_dir", "met_em_dir"],
}


@tool(name="prepare_radar_obsgrid", show_result=True)
@log_tool("准备 OBSGRID")
def _handle_prepare_radar_obsgrid(
    obs_dir: str,
    output_dir: str = "",
    domain: int = 4,
    met_em_dir: str = "",
    qc_wind_max: float = 50.0,
    qc_wind_min: float = 0.01,
    qc_snr_min: float = -10.0,
) -> str:
    """将 little_r 格式的雷达观测转换为 WRF OBS_DOMAIN 格式。

    OBSGRID 的 Python 替代品 —— 读取 little_r .obs 文件（由 convert_radar_to_obs 生成），
    应用质量控制并进行 met_em 气压插值，输出 OBS_DOMAIN{domain}01 文件。

    此工具应在 WPS 运行完成后、real.exe 运行之前调用，
    以便 OBS_DOMAIN 文件在 WRF 启动时就位。

    Args:
        obs_dir: little_r .obs 文件所在目录
        output_dir: OBS_DOMAIN 输出目录（留空则输出到 obs_dir）
        domain: WRF 域编号
        met_em_dir: met_em 文件目录（必填）
        qc_wind_max: 风速 QC 上限 (m/s)
        qc_wind_min: 风速 QC 下限 (m/s)
        qc_snr_min: SNR QC 下限 (dB)
    """
    # info("[tool calling]: prepare_radar_obsgrid")
    info(f"准备 OBSGRID: obs_dir={obs_dir}, domain={domain}")

    obs_path = Path(obs_dir)
    if not obs_path.exists() or not obs_path.is_dir():
        return json.dumps({
            "status": "failed",
            "error": f"obs_dir 不存在: {obs_dir}",
        }, ensure_ascii=False)
    if not met_em_dir:
        return json.dumps({
            "status": "failed",
            "error": "met_em_dir 必填；WRF FDDA 风廓线需要有效气压，不能使用缺省值",
        }, ensure_ascii=False)

    # 查找 little_r .obs 文件
    obs_files = list(obs_path.glob("*.obs"))
    if not obs_files:
        return json.dumps({
            "status": "failed",
            "error": f"obs_dir 中没有 .obs 文件: {obs_dir}",
        }, ensure_ascii=False)

    out_dir = Path(output_dir) if output_dir else obs_path
    out_dir.mkdir(parents=True, exist_ok=True)

    # 读取站点信息
    metadata = _parse_metadata_from_obs_dir(obs_dir)
    station = (metadata or {}).get("station", {})

    all_reports = []
    for obs_file in obs_files:
        reports = _parse_little_r_reports(obs_file)
        all_reports.extend(reports)

    if not all_reports:
        return json.dumps({
            "status": "failed",
            "error": f"无法解析 {obs_files[0].name} 中的任何报告",
        }, ensure_ascii=False)

    # Preserve report timestamps and apply QC independently to each profile.
    qc_stats = {"total": 0, "passed": 0, "rejected_speed_max": 0,
                 "rejected_speed_min": 0, "rejected_snr": 0}
    valid_reports = []
    for report in all_reports:
        report_levels = []
        for lev in report.get("levels", []):
            qc_stats["total"] += 1
            ws = lev.get("wind_speed", -888888.0)
            if ws > qc_wind_max:
                qc_stats["rejected_speed_max"] += 1
                continue
            if ws < qc_wind_min:
                qc_stats["rejected_speed_min"] += 1
                continue
            qc_stats["passed"] += 1
            report_levels.append(dict(lev))
        if report_levels:
            valid_reports.append({**report, "levels": report_levels})

    if not valid_reports:
        return json.dumps({
            "status": "failed",
            "error": "QC 后无有效高度层",
            "qc_stats": qc_stats,
        }, ensure_ascii=False)

    detail(f"QC: {qc_stats['passed']}/{qc_stats['total']} 层通过")

    pressure_interp_meta = {"stations": []}
    try:
        from app.data_sources.handlers.radar.pressure_interp import interp_pressure_at_station

        reports_by_station: dict[tuple, list[dict]] = {}
        for report in valid_reports:
            key = (
                report.get("station_id", "CDWL"),
                round(float(report["lat"]), 6),
                round(float(report["lon"]), 6),
                round(float(report["elevation"]), 1),
            )
            reports_by_station.setdefault(key, []).append(report)

        total_interpolated = 0
        for (station_id, lat, lon, elevation), station_reports in reports_by_station.items():
            heights = [
                lev["height_msl"]
                for report in station_reports
                for lev in report["levels"]
            ]
            pres_result, station_interp_meta = interp_pressure_at_station(
                met_em_dir=met_em_dir,
                domain=domain,
                station_lat=float(lat),
                station_lon=float(lon),
                obs_heights_msl=heights,
            )
            if any(float(value) <= 0 for value in pres_result):
                return json.dumps({
                    "status": "failed",
                    "error": f"站点 {station_id} 部分观测高度超出 met_em 垂直范围，无法得到有效气压",
                    "pressure_interp": station_interp_meta,
                }, ensure_ascii=False)
            p_idx = 0
            for report in station_reports:
                for lev in report["levels"]:
                    lev["pressure_hpa"] = float(pres_result[p_idx])
                    p_idx += 1
            total_interpolated += station_interp_meta.get("n_interpolated", 0)
            pressure_interp_meta["stations"].append({
                "station_id": station_id,
                **station_interp_meta,
            })

        pressure_interp_meta["n_stations"] = len(reports_by_station)
        pressure_interp_meta["n_interpolated"] = total_interpolated
        info(f"气压插值完成: {total_interpolated} 层, {len(reports_by_station)} 个站点")
    except Exception as e:
        return json.dumps({
            "status": "failed",
            "error": f"气压插值失败: {e}",
        }, ensure_ascii=False)

    # 写入 OBS_DOMAIN 文件
    from app.data_sources.handlers.radar.obs_domain import write_obs_domain

    obs_domain_path = out_dir / f"OBS_DOMAIN{domain}01"
    result = write_obs_domain(
        path=obs_domain_path,
        domain=domain,
        reports=valid_reports,
    )

    info(f"OBS_DOMAIN 已写入: {obs_domain_path} ({result['num_reports']} 时次, {result['num_levels']} 层)")

    return json.dumps({
        "status": "succeeded",
        "file": result["file"],
        "domain": domain,
        "station": result["station"],
        "num_reports": result["num_reports"],
        "num_levels": result["num_levels"],
        "num_valid": result["num_valid"],
        "qc_stats": qc_stats,
        "pressure_interp": pressure_interp_meta,
        "hint": (
            f"OBS_DOMAIN{domain}01 已生成。请在 run_wrf 之前将文件上传到远程 WRF 运行目录。"
            f" namelist.input 需要设置 obs_nudge_opt=1, obs_nudge_wind=1。"
        ),
    }, ensure_ascii=False)


# ── 导出 ────────────────────────────────────────────────────────────────

OBSGRID_TOOLS = [
    _handle_prepare_radar_obsgrid,
]
