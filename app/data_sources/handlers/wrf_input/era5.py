"""ERA5 数据源 Handler — 检查本地已有文件。

注意：ERA5 下载是异步的（官方服务器处理慢），
实际的下载工作由 download_wrf_input 工具提交到后台子进程完成。
此 handler 只负责检查文件是否已存在，不做同步下载。
"""

from __future__ import annotations

import json
from pathlib import Path

from app.data_sources.interface import DataSourceHandler, FetchResult


class Era5Handler(DataSourceHandler):
    """ERA5 数据源 — 检测本地已有文件。"""

    def fetch(self, source_config: dict, params: dict, target_dir: str) -> FetchResult:
        # 从 params 获取日期和输出目录
        date_str = params.get("date", "")
        target = Path(target_dir)

        if not target.exists():
            return FetchResult.failed(
                message=f"输出目录不存在: {target_dir}。请用 download_wrf_input(source_id='era5', ...) 提交后台下载",
            )

        # 如果指定日期，检查对应文件是否存在
        if date_str:
            days = _parse_dates(date_str)
            if not days:
                return FetchResult.failed(message=f"无法解析日期: {date_str}")

            existing = []
            missing = []
            for year, month, day in days:
                date_key = f"{year}{month}{day}"
                f2d = list(target.glob(f"2d_{date_key}_*.grib"))
                f3d = list(target.glob(f"3d_{date_key}_*.grib"))
                if f2d and f3d:
                    existing.append(date_key)

            if len(existing) < len(days):
                missing = [f"{d[0]}{d[1]}{d[2]}" for d in days if f"{d[0]}{d[1]}{d[2]}" not in existing]
                return FetchResult.failed(
                    message=f"有 {len(days) - len(existing)} 天数据缺失，请用 download_wrf_input 下载",
                )

            files = []
            for date_key in existing:
                files.extend(str(p) for p in target.glob(f"*_{date_key}_*.grib"))
            return FetchResult.succeeded(
                message=f"ERA5 数据已就绪: {len(existing)} 天 ({date_str})",
                files=files,
                data={"days": len(existing), "path": target_dir},
            )

        # 无日期参数，检查目录中是否有任何文件
        gribs = list(target.glob("*.grib"))
        if not gribs:
            return FetchResult.failed(
                message=f"{target_dir} 中没有 GRIB 文件。请用 download_wrf_input 下载 ERA5 数据",
            )

        return FetchResult.succeeded(
            message=f"ERA5 数据已就绪: {len(gribs)} 个 GRIB 文件在 {target_dir}",
            files=[str(f) for f in gribs],
            data={"file_count": len(gribs), "path": target_dir},
        )


def _parse_dates(date_str: str) -> list[list[str]]:
    """解析日期字符串。"""
    from datetime import datetime, timedelta

    date_str = date_str.strip()
    if "-" in date_str:
        parts = date_str.split("-")
        try:
            start = datetime.strptime(parts[0].strip(), "%Y%m%d")
            end = datetime.strptime(parts[1].strip(), "%Y%m%d")
        except ValueError:
            return []
        days = []
        cur = start
        while cur <= end:
            days.append([cur.strftime("%Y"), cur.strftime("%m"), cur.strftime("%d")])
            cur += timedelta(days=1)
        return days
    try:
        dt = datetime.strptime(date_str, "%Y%m%d")
        return [[dt.strftime("%Y"), dt.strftime("%m"), dt.strftime("%d")]]
    except ValueError:
        return []
