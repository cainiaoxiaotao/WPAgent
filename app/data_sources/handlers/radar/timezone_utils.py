"""CDWL 雷达 CSV 时间戳时区处理。

CSV 文件时间戳通常为北京时间 (CST, UTC+8)，
WRF OBS_DOMAIN 和 little_r 格式需要 UTC 时间。
提供可配置的源时区 → UTC 转换。
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

# 已知时区偏移（快速查找，避免 ZoneInfo 开销）
_FIXED_OFFSETS: dict[str, timedelta] = {
    "UTC": timedelta(hours=0),
    "CST": timedelta(hours=8),        # China Standard Time
    "BJ": timedelta(hours=8),         # Beijing Time
    "Asia/Shanghai": timedelta(hours=8),
    "Asia/Chongqing": timedelta(hours=8),
    "Asia/Hong_Kong": timedelta(hours=8),
    "Asia/Taipei": timedelta(hours=8),
    "JST": timedelta(hours=9),        # Japan Standard Time
    "KST": timedelta(hours=9),        # Korea Standard Time
}


def parse_radar_filename_timestamp(
    filename: str,
    source_tz: str = "Asia/Shanghai",
) -> tuple[datetime, datetime, str]:
    """从 CDWL 雷达 CSV 文件名解析时间戳并转换为 UTC。

    Args:
        filename: CSV 文件名 (如 RADAR_Z_RADR_I_209-1_20260522000309_P_CDWL_PPI_激光雷达.csv)
        source_tz: 源时区名称或偏移别名（默认 "Asia/Shanghai"）

    Returns:
        (utc_datetime, source_datetime, timezone_name)

    Raises:
        ValueError: 无法从文件名解析时间戳或未知时区
    """
    m = re.search(r"_(\d{14})_", filename)
    if not m:
        raise ValueError(f"无法从文件名解析时间戳: {filename}")

    src_dt = datetime.strptime(m.group(1), "%Y%m%d%H%M%S")
    offset = _resolve_offset(source_tz)
    utc_dt = src_dt - offset

    return utc_dt, src_dt, source_tz


def _resolve_offset(tz_name: str) -> timedelta:
    """将时区名称解析为 UTC 偏移。"""
    if tz_name in _FIXED_OFFSETS:
        return _FIXED_OFFSETS[tz_name]
    try:
        from zoneinfo import ZoneInfo
        sample = datetime(2026, 1, 1, tzinfo=ZoneInfo(tz_name))
        offset = sample.utcoffset()
        if offset is not None:
            return offset
    except Exception:
        pass
    raise ValueError(f"未知时区或无法获取偏移: {tz_name}")


def format_utc_for_filename(dt: datetime) -> str:
    """格式化 UTC 时间为文件命名用字符串。"""
    return dt.strftime("%Y%m%d_%H%M%S")


def utc_to_little_r_time(dt: datetime) -> str:
    """格式化 UTC 时间为 little_r header 格式。"""
    return dt.strftime("%Y-%m-%d_%H:%M:%S")
