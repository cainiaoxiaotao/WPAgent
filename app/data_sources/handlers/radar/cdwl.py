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
import hashlib
import json
import math
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable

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


def _normalize_station_ids(value: object) -> set[str]:
    """规整可选站点筛选条件。"""
    if not isinstance(value, (list, tuple, set)):
        return set()
    return {
        _safe_station_id(str(station_id))
        for station_id in value
        if str(station_id).strip()
    }


def _normalize_bbox(value: object) -> tuple[float, float, float, float] | None:
    """规整 [south, west, north, east] 空间范围。"""
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    try:
        south, west, north, east = (float(item) for item in value)
    except (TypeError, ValueError):
        return None
    if south > north or west > east:
        return None
    return south, west, north, east


def _inside_bbox(
    lat: float | None,
    lon: float | None,
    bbox: tuple[float, float, float, float] | None,
) -> bool:
    """判断站点是否位于筛选范围内；未设置范围时始终保留。"""
    if bbox is None:
        return True
    if lat is None or lon is None:
        return False
    south, west, north, east = bbox
    return south <= lat <= north and west <= lon <= east


def _notify_progress(
    callback: Callable[[int, int], None] | None,
    processed: int,
    total: int,
) -> None:
    """调用可选进度回调，日志失败不得影响数据转换。"""
    if callback is None:
        return
    try:
        callback(processed, total)
    except Exception:
        pass


def _station_file_token(station_id: str) -> str:
    """生成适合文件名的短站点标识，完整 ID 仍保存在元数据中。"""
    safe = _safe_station_id(station_id)
    if len(safe) <= 20:
        return safe
    digest = hashlib.sha1(safe.encode("utf-8")).hexdigest()[:8]
    return f"{safe[:11]}_{digest}"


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
        selected_station_ids = _normalize_station_ids(params.get("station_ids"))
        domain_bbox = _normalize_bbox(params.get("domain_bbox"))
        progress_callback = params.get("_progress_callback")
        if not callable(progress_callback):
            progress_callback = None

        out = Path(target_dir)
        out.mkdir(parents=True, exist_ok=True)

        csv_files = sorted(src.glob("*.csv"))
        if not csv_files:
            csv_files = sorted(src.rglob("*.csv"))
        if not csv_files:
            return FetchResult.failed(message=f"目录下没有 CSV 文件: {data_dir}")

        station_groups: dict[str, dict] = {}
        parse_errors = 0
        station_filtered = 0
        time_filtered = 0
        space_filtered = 0

        # 先按站点、时间和空间范围确定本次真正需要转换的文件。
        # 进度回调随后只统计候选文件，避免把目录中的历史数据算进转换进度。
        candidate_files: list[tuple[Path, str, datetime]] = []
        station_inside_domain: dict[str, bool] = {}
        for csv_path in csv_files:
            station_id = _safe_station_id(_parse_station_id(csv_path.name))
            if selected_station_ids and station_id not in selected_station_ids:
                station_filtered += 1
                continue

            try:
                utc_ts, _, _ = parse_radar_filename_timestamp(
                    csv_path.name, source_tz=source_tz
                )
            except ValueError:
                parse_errors += 1
                continue

            if t_start and utc_ts.replace(tzinfo=None) < t_start:
                time_filtered += 1
                continue
            if t_end and utc_ts.replace(tzinfo=None) > t_end:
                time_filtered += 1
                continue

            if domain_bbox is not None:
                inside_domain = station_inside_domain.get(station_id)
                if inside_domain is None:
                    try:
                        with open(csv_path, encoding="utf-8-sig") as fh:
                            next(fh, "")
                            metadata_line = next(fh, "")
                    except Exception:
                        parse_errors += 1
                        continue
                    metadata = _parse_metadata_line(metadata_line)
                    if metadata.get("lat") is None or metadata.get("lon") is None:
                        parse_errors += 1
                        continue
                    inside_domain = _inside_bbox(
                        metadata.get("lat"),
                        metadata.get("lon"),
                        domain_bbox,
                    )
                    station_inside_domain[station_id] = inside_domain
                if not inside_domain:
                    space_filtered += 1
                    continue

            candidate_files.append(
                (csv_path, station_id, utc_ts.replace(tzinfo=None))
            )

        if not candidate_files:
            return FetchResult.failed(
                message=(
                    f"在 {len(csv_files)} 个 CSV 中没有找到符合站点、时间和空间范围的文件"
                ),
                errors=[] if parse_errors == 0 else [f"{parse_errors} 个文件预筛选失败"],
            )

        progress_interval = max(
            1,
            min(250, len(candidate_files) // 20 or 1),
        )
        for index, (csv_path, station_id, utc_ts) in enumerate(
            candidate_files,
            start=1,
        ):
            try:
                with open(csv_path, encoding="utf-8-sig") as fh:
                    rows = list(csv.reader(fh))
            except Exception:
                parse_errors += 1
                if index % progress_interval == 0 or index == len(candidate_files):
                    _notify_progress(progress_callback, index, len(candidate_files))
                continue

            if len(rows) < 5:
                parse_errors += 1
                if index % progress_interval == 0 or index == len(candidate_files):
                    _notify_progress(progress_callback, index, len(candidate_files))
                continue

            meta = _parse_metadata_line(",".join(rows[1]) if len(rows) > 1 else "")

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
                group["profiles"].setdefault(utc_ts, []).extend(levels)
                group["file_count"] += 1

            if index % progress_interval == 0 or index == len(candidate_files):
                _notify_progress(progress_callback, index, len(candidate_files))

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
        # staging 与最终产物同盘，保证提交可原子移动；名称保持足够短，
        # 避免较深的 SimulationCase 目录在 Windows 下超过 MAX_PATH。
        staging = out.parent / f".r-{uuid.uuid4().hex[:6]}"
        staging.mkdir(parents=True, exist_ok=False)
        try:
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
                    agg = _aggregate_levels(
                        levs,
                        station_info["alt"] or 0,
                        height_interval,
                        max_height_agl,
                    )
                    if agg:
                        aggregated[ts] = agg

                if not aggregated:
                    continue

                first_ts = min(aggregated.keys())
                file_token = _station_file_token(station_id)
                file_name = (
                    f"radar_{file_token}_"
                    f"{first_ts.strftime('%Y%m%d_%H%M%S')}.obs"
                )
                staged_path = staging / file_name
                final_path = out / file_name
                meta = write_little_r_file(
                    path=staged_path,
                    station_id=station_id,
                    lat=station_info["lat"],
                    lon=station_info["lon"],
                    elevation=station_info["alt"] or 0,
                    profiles=aggregated,
                )
                meta["file"] = str(final_path.resolve())
                output_files.append(str(final_path))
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
                    "time_range": {
                        "start": min(aggregated).isoformat(),
                        "end": max(aggregated).isoformat(),
                    },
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
                "selected_csvs": len(candidate_files),
                "filters": {
                    "station_ids": sorted(selected_station_ids),
                    "domain_bbox": list(domain_bbox) if domain_bbox else None,
                    "time_start_utc": t_start.isoformat() if t_start else None,
                    "time_end_utc": t_end.isoformat() if t_end else None,
                },
                "filtered_files": {
                    "station": station_filtered,
                    "time": time_filtered,
                    "space": space_filtered,
                },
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

            staged_meta = staging / "radar_metadata.json"
            staged_meta.write_text(
                json.dumps(meta_out, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            out.mkdir(parents=True, exist_ok=True)
            for old_path in [*out.glob("radar_*.obs"), out / "radar_metadata.json"]:
                old_path.unlink(missing_ok=True)
            for staged_path in staging.iterdir():
                staged_path.replace(out / staged_path.name)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

        meta_path = out / "radar_metadata.json"
        return FetchResult.succeeded(
            message=(
                f"CDWL 雷达已转换: {total_files_parsed} 个文件、"
                f"{len(station_meta)} 个站点 → {total_profiles} 个时次风廓线"
            ),
            files=[*output_files, str(meta_path)],
            data=meta_out,
        )
