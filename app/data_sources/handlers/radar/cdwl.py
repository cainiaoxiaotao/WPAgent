"""CDWL 激光雷达 PPI → WPAgent 风廓线中间格式 Handler。

CSV 格式:
  Line 1: 空
  Line 2: 型号:激光雷达,纬度:{lat},经度:{lon},海拔:{alt},
  Line 3: 空
  Line 4: Distance,v,SNR,...,wind_speed,wind_direction,az_position,el_position
  Line 5+: {dist},{v},{snr},...,{ws},{wd},{az},{el}

文件名: RADAR_Z_RADR_I_209-1_{YYYYMMDDHHMMSS}_P_CDWL_PPI_激光雷达.csv
时间戳默认为北京时间 (CST, UTC+8)，可配置 source_timezone 参数。

输出: WPAgent 固定宽度风廓线文件。
    高度已转为 MSL (height_msl = height_agl + station_alt)。
"""

from __future__ import annotations

import csv
import json
import math
import re
from datetime import datetime
from pathlib import Path

from app.data_sources.interface import DataSourceHandler, FetchResult

from .timezone_utils import parse_radar_filename_timestamp
from .little_r import write_little_r_file

# CSV 列索引
COL_MAP = {
    "distance": 0,
    "v": 1,
    "snr": 2,
    "bw": 4,
    "cnr": 6,
    "wind_speed": 8,
    "wind_direction": 9,
    "azimuth": 10,
    "elevation": 11,
}

_MISSING = -888888.0


# ── 辅助函数 ─────────────────────────────────────────────────────────────


def _safe_float(v: str) -> float | None:
    try:
        return float(v.strip())
    except (ValueError, AttributeError):
        return None


def _is_valid(v: str | float) -> bool:
    if isinstance(v, str):
        v = v.strip()
        if not v:
            return False
        try:
            v = float(v)
        except ValueError:
            return False
    return abs(v) < 900 and v > -900


def _ws_wd_to_uv(ws: float, wd: float) -> tuple[float, float]:
    """气象风向转 u/v 分量。"""
    rad = math.radians(wd)
    u = -ws * math.sin(rad)
    v = -ws * math.cos(rad)
    return u, v


def _range_to_height_agl(dist_m: float, elev_deg: float) -> float:
    """斜距转高度 AGL (m)。"""
    return dist_m * math.sin(math.radians(elev_deg))


def _parse_metadata_line(line: str) -> dict:
    lat = lon = alt = None
    parts = line.strip().split(",")
    for p in parts:
        p = p.strip()
        if p.startswith("纬度:"):
            lat = _safe_float(p[3:])
        elif p.startswith("经度:"):
            lon = _safe_float(p[3:])
        elif p.startswith("海拔:"):
            alt = _safe_float(p[3:])
    return {"lat": lat, "lon": lon, "alt": alt}


def _parse_station_id(filename: str) -> str:
    """从 CDWL 文件名提取站点 ID。"""
    match = re.search(r"RADAR_Z_RADR_I_(.*?)_\d{14}_", filename)
    if not match:
        return "CDWL"
    return match.group(1)


def _safe_station_id(value: str) -> str:
    """将站点 ID 规整为适合文件名的短字符串。"""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("_")
    return cleaned or "CDWL"


def _parse_iso_time(s: str) -> datetime | None:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y%m%d_%H%M%S", "%Y%m%d%H%M%S"):
        try:
            return datetime.strptime(s, fmt)
        except (ValueError, TypeError):
            continue
    return None


def _normalize_time_param(value: object) -> datetime | None:
    """将可选时间参数规整为 datetime；无效 schema 字典按未传处理。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, str):
        return _parse_iso_time(value)
    return None


def _aggregate_levels(
    levels: list[dict],
    station_alt: float,
    height_interval: int = 50,
    max_height_agl: int = 500,
) -> list[dict]:
    """按高度间隔聚合分层并转换为 MSL。

    Args:
        levels: 原始高度层数据 (height_agl)
        station_alt: 站点海拔 (m)
        height_interval: 聚合间隔 (m)
        max_height_agl: 最大高度 AGL (m)

    Returns:
        聚合后的高度层数据 (height_msl)
    """
    binned: dict[int, list[dict]] = {}
    for lev in levels:
        h_agl = lev["height_agl"]
        if h_agl > max_height_agl:
            continue
        bin_idx = round(h_agl / height_interval) * height_interval
        binned.setdefault(bin_idx, []).append(lev)

    result = []
    for bin_h_agl in sorted(binned.keys()):
        entries = binned[bin_h_agl]
        u_avg = sum(e["u"] for e in entries) / len(entries)
        v_avg = sum(e["v"] for e in entries) / len(entries)
        ws_avg = sum(e["wind_speed"] for e in entries) / len(entries)
        wd_avg = sum(e["wind_direction"] for e in entries) / len(entries)
        h_msl = float(bin_h_agl) + station_alt
        result.append({
            "height_msl": h_msl,
            "pressure_hpa": _MISSING,
            "wind_speed": ws_avg,
            "wind_direction": wd_avg,
            "u": u_avg,
            "v": v_avg,
        })
    return result


# ── Handler ────────────────────────────────────────────────────────────────


class CdwlRadarHandler(DataSourceHandler):
    """CDWL 激光雷达 PPI → WPAgent 风廓线中间格式转换。"""

    def fetch(self, source_config: dict, params: dict, target_dir: str) -> FetchResult:
        data_dir = params.get("data_dir", "")
        if not data_dir:
            return FetchResult.failed(message="缺少必填参数 data_dir")

        src = Path(data_dir)
        if not src.exists() or not src.is_dir():
            return FetchResult.failed(message=f"目录不存在: {data_dir}")

        t_start = _normalize_time_param(params.get("time_start"))
        t_end = _normalize_time_param(params.get("time_end"))

        source_tz = params.get("source_timezone", "Asia/Shanghai")
        height_interval = params.get("height_interval", 50)
        max_height_agl = params.get("max_height", 500)

        out = Path(target_dir)
        out.mkdir(parents=True, exist_ok=True)

        csv_files = sorted(src.glob("*.csv"))
        if not csv_files:
            csv_files = sorted(src.rglob("*.csv"))
        if not csv_files:
            return FetchResult.failed(message=f"目录下没有 CSV 文件: {data_dir}")

        station_groups: dict[str, dict] = {}
        parse_errors = 0

        for csv_path in csv_files:
            try:
                utc_ts, src_ts, _ = parse_radar_filename_timestamp(
                    csv_path.name, source_tz=source_tz
                )
            except ValueError:
                parse_errors += 1
                continue

            if t_start and utc_ts.replace(tzinfo=None) < t_start:
                continue
            if t_end and utc_ts.replace(tzinfo=None) > t_end:
                continue

            try:
                with open(csv_path, encoding="utf-8-sig") as fh:
                    rows = list(csv.reader(fh))
            except Exception:
                parse_errors += 1
                continue

            if len(rows) < 5:
                continue

            meta = _parse_metadata_line(",".join(rows[1]) if len(rows) > 1 else "")
            station_id = _safe_station_id(_parse_station_id(csv_path.name))
            group = station_groups.setdefault(
                station_id,
                {
                    "station_id": station_id,
                    "station": {"lat": None, "lon": None, "alt": 0},
                    "profiles": {},
                    "file_count": 0,
                },
            )
            if meta.get("lat") is not None:
                group["station"] = meta

            levels = []
            for row in rows[4:]:
                if len(row) < 12:
                    continue
                ws = _safe_float(row[COL_MAP["wind_speed"]])
                wd = _safe_float(row[COL_MAP["wind_direction"]])
                dist = _safe_float(row[COL_MAP["distance"]])
                el = _safe_float(row[COL_MAP["elevation"]])

                if not all(v is not None for v in (ws, wd, dist, el)):
                    continue
                if not _is_valid(ws) or not _is_valid(wd):
                    continue

                h_agl = _range_to_height_agl(dist, el)
                u, v = _ws_wd_to_uv(ws, wd)

                levels.append({
                    "height_agl": h_agl,
                    "wind_speed": ws,
                    "wind_direction": wd,
                    "u": u,
                    "v": v,
                })

            if levels:
                group["profiles"].setdefault(utc_ts.replace(tzinfo=None), []).extend(levels)
                group["file_count"] += 1

        station_groups = {
            station_id: group
            for station_id, group in station_groups.items()
            if group["profiles"]
        }

        if not station_groups:
            return FetchResult.failed(
                message=f"无法从 {len(csv_files)} 个 CSV 中解析到有效风场数据",
                errors=[] if parse_errors == 0 else [f"{parse_errors} 个文件解析失败"],
            )

        # 用户参数覆盖站址
        if len(station_groups) == 1:
            only_group = next(iter(station_groups.values()))
            for key, pkey in [("lat", "station_lat"), ("lon", "station_lon"), ("alt", "station_alt")]:
                val = params.get(pkey)
                if isinstance(val, (int, float)):
                    only_group["station"][key] = float(val)

        output_files: list[str] = []
        station_meta: list[dict] = []
        all_profile_times: list[datetime] = []
        total_files_parsed = 0
        total_profiles = 0
        total_levels = 0

        for station_id, group in sorted(station_groups.items()):
            station_info = group["station"]
            profiles = group["profiles"]
            total_files_parsed += group["file_count"]

            if station_info["lat"] is None or station_info["lon"] is None:
                return FetchResult.failed(
                    message=f"无法确定站点 {station_id} 经纬度，请检查 CSV 元数据或单站点调用时提供 station_lat/station_lon"
                )

            aggregated: dict[datetime, list[dict]] = {}
            for ts, levs in profiles.items():
                agg = _aggregate_levels(levs, station_info["alt"] or 0, height_interval, max_height_agl)
                if agg:
                    aggregated[ts] = agg

            if not aggregated:
                continue

            first_ts = min(aggregated.keys())
            obs_path = out / f"radar_{station_id}_{first_ts.strftime('%Y%m%d_%H%M%S')}.obs"
            meta = write_little_r_file(
                path=obs_path,
                station_id=station_id,
                lat=station_info["lat"],
                lon=station_info["lon"],
                elevation=station_info["alt"] or 0,
                profiles=aggregated,
            )
            output_files.append(str(obs_path))
            all_profile_times.extend(aggregated.keys())
            total_profiles += len(aggregated)
            total_levels += meta.get("num_levels", 0)
            station_meta.append({
                "station_id": station_id,
                "station": {
                    "lat": station_info["lat"],
                    "lon": station_info["lon"],
                    "alt": station_info["alt"] or 0,
                },
                "files_parsed": group["file_count"],
                "time_profiles": len(aggregated),
                "profile_exchange_meta": meta,
            })

        if not output_files:
            return FetchResult.failed(message="高度聚合后无有效数据")

        first_station = station_meta[0]["station"]

        meta_out = {
            "source": "cdwl",
            "data_dir": data_dir,
            "source_timezone": source_tz,
            "station": first_station,
            "stations": station_meta,
            "station_count": len(station_meta),
            "files_parsed": total_files_parsed,
            "files_failed": parse_errors,
            "total_csvs": len(csv_files),
            "time_profiles": total_profiles,
            "time_range": {
                "start": min(all_profile_times).isoformat(),
                "end": max(all_profile_times).isoformat(),
                "requested_start": t_start.isoformat() if t_start else None,
                "requested_end": t_end.isoformat() if t_end else None,
            },
            "height_config": {
                "interval_m": height_interval,
                "max_agl_m": max_height_agl,
                "height_reference": "MSL",
                "conversion": "height_msl = height_agl + station_altitude",
            },
            "output_files": output_files,
            "profile_exchange_meta": station_meta[0]["profile_exchange_meta"],
        }

        meta_path = out / "radar_metadata.json"
        meta_path.write_text(json.dumps(meta_out, ensure_ascii=False, indent=2), encoding="utf-8")

        return FetchResult.succeeded(
            message=(
                f"CDWL 雷达已转换: {total_files_parsed} 个文件、"
                f"{len(station_meta)} 个站点 → {total_profiles} 个时次风廓线"
            ),
            files=[*output_files, str(meta_path)],
            data=meta_out,
        )
