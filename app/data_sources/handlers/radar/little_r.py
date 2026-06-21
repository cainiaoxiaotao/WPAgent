"""WPAgent 固定宽度风廓线中间文件写入器。

该文件只在 WPAgent 的雷达转换链路内部使用；WRF 实际读取的是
``obs_domain.py`` 生成并校验的 ``OBS_DOMAIN`` 文件。
"""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path

_MISSING = -888888.0


def _is_valid(v: float) -> bool:
    return not math.isnan(v) and v != _MISSING and abs(v) < 1e8


def _write_single_report(
    f,
    station_id: str,
    lat: float, lon: float, elevation: float,
    timestamp: datetime,
    levels: list[dict],
):
    """写一个时次的固定宽度风廓线报告。"""
    # Filter valid levels
    valid_levels = [lev for lev in levels if _is_valid(lev.get("height_msl", _MISSING))]
    if not valid_levels:
        return

    date_str = timestamp.strftime("%Y-%m-%d_%H:%M:%S")
    num_lev = len(valid_levels)

    # Human-readable report boundary and timestamp.
    f.write("-" * 78 + "\n")
    f.write(f"  FILE: cdwl  STATION: {station_id:<20s}  TIME: {date_str}\n")
    f.write("-" * 78 + "\n")

    # Location line: lat(10.3f) lon(10.3f) elevation(7.1f) num_levels(5d)
    f.write(f"{lat:10.3f}{lon:10.3f}{elevation:7.1f}{num_lev:5d}\n")

    # Data lines: one per level
    for lev in sorted(valid_levels, key=lambda x: x.get("height_msl", 0)):
        h = lev.get("height_msl", _MISSING)
        p = lev.get("pressure_hpa", _MISSING)
        ws = lev.get("wind_speed", _MISSING)
        wd = lev.get("wind_direction", _MISSING)
        u = lev.get("u", _MISSING)
        v = lev.get("v", _MISSING)

        # 16 pairs of (source_code F12.5, value F7.0)
        # Format: each pair = 12 chars for source/FM code + 7 chars for value
        pairs = [
            ("MISS", p),       # pressure
            ("MISS", _MISSING), # pressure qc
            ("FM  ", h),       # height
            ("MISS", _MISSING), # height qc
            ("MISS", _MISSING), # temperature
            ("MISS", _MISSING), # temp qc
            ("MISS", _MISSING), # dewpoint
            ("MISS", _MISSING), # dewpoint qc
            ("FM  ", ws),      # wind speed
            ("MISS", _MISSING), # speed qc
            ("FM  ", wd),      # wind direction
            ("MISS", _MISSING), # dir qc
            ("FM  ", u),       # u-component
            ("MISS", _MISSING), # u qc
            ("FM  ", v),       # v-component
            ("MISS", _MISSING), # v qc
        ]

        line_parts = []
        for src, val in pairs:
            line_parts.append(f"{src:>12.5s}")
            if val == _MISSING or math.isnan(val):
                line_parts.append(f"{_MISSING:7.0f}")
            else:
                line_parts.append(f"{val:7.1f}")
        f.write("".join(line_parts) + "\n")


def write_little_r_file(
    path: str | Path,
    station_id: str,
    lat: float, lon: float, elevation: float,
    profiles: dict[datetime, list[dict]],
) -> dict:
    """写入多时次 WPAgent 风廓线中间文件。

    Args:
        path: 输出路径
        station_id: 站点 ID (如 "CDWL")
        lat: 纬度
        lon: 经度
        elevation: 站点海拔 (m)
        profiles: {datetime: [level_dict, ...]} 每个时次各高度层的字典
            每个 level_dict 含: pressure_hpa, height_msl, wind_speed, wind_direction, u, v

    Returns:
        元数据字典
    """
    path = Path(path)
    total_reports = len(profiles)
    total_levels = 0

    with open(path, "w", encoding="utf-8") as f:
        for ts in sorted(profiles.keys()):
            levels = profiles[ts]
            valid = [lev for lev in levels if _is_valid(lev.get("height_msl", _MISSING))]
            if valid:
                _write_single_report(f, station_id, lat, lon, elevation, ts, levels)
                total_levels += len(valid)

    return {
        "file": str(path.resolve()),
        "station_id": station_id,
        "station": {"lat": lat, "lon": lon, "elevation_m": elevation},
        "num_reports": total_reports,
        "num_levels": total_levels,
        "format": "WPAgent fixed-width wind-profile exchange",
    }
