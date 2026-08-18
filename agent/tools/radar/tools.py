"""雷达数据工具 — 注册和使用 CDWL 激光雷达数据。

工具:
  register_radar_source: 注册雷达数据源（指定数据目录和站址信息）
  convert_radar_to_obs:  将雷达 CSV 转换为 WPAgent 风廓线中间格式
"""

from __future__ import annotations

from agent.output import info
from agent.records.simulation_records import register_artifact
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from agno.tools import tool
from agent.output import log_tool


# ── 工具 1. 注册雷达数据源 ─────────────────────────────────────────────

REGISTER_RADAR_SCHEMA = {
    "type": "object",
    "properties": {
        "data_dir": {
            "type": "string",
            "description": "CDWL 雷达 CSV 文件目录；可为单日目录 data/sources/radar_csv/{station}/{date}，也可为 radar_csv 根目录",
        },
        "station_lat": {
            "type": "number",
            "description": "站点纬度（不传则自动从 CSV 元数据行读取）",
        },
        "station_lon": {
            "type": "number",
            "description": "站点经度（不传则自动从 CSV 元数据行读取）",
        },
        "station_alt": {
            "type": "number",
            "description": "站点海拔（不传则自动从 CSV 元数据行读取）",
        },
        "copy_to_default": {
            "type": "boolean",
            "description": "是否将数据复制到 data/sources/radar_csv/{station}/{date}/ 默认结构（推荐，方便系统管理）",
        },
        "source_timezone": {
            "type": "string",
            "description": "CSV 文件名时间戳所用时区，默认 Asia/Shanghai；只影响观测时间转换，不改变模拟时段",
        },
    },
    "required": ["data_dir"],
}


@tool(name="register_radar_source", show_result=True)
@log_tool("注册雷达源")
def _handle_register_radar_source(
    data_dir: str,
    station_lat: float = 0,
    station_lon: float = 0,
    station_alt: float = 0,
    copy_to_default: bool = False,
    source_timezone: str = "Asia/Shanghai",
) -> str:
    """注册 CDWL 激光雷达数据源。

    用户有雷达数据时，先调用此工具检查并注册数据目录。
    单站点目录返回一个站点，多站点根目录返回完整站点清单；不得用第一个
    CSV 的位置代表整个目录。
    注册成功后即可调用 convert_radar_to_obs 进行格式转换。

    此工具会：
    1. 验证 data_dir 是否存在且包含 CSV 文件
    2. 从各站点 CSV 元数据读取并验证完整站点清单
    3. 将数据源信息写入用户源列表，下次可直接用 fetch_data("cdwl", ...)
    4. 如果 copy_to_default=True 且 data_dir 不在默认目录下，自动复制
    """
    # info("[tool calling]: register_radar_source")
    # 验证目录
    d = Path(data_dir)
    if not d.exists() or not d.is_dir():
        return json.dumps({
            "status": "failed",
            "error": f"目录不存在: {data_dir}",
        }, ensure_ascii=False)

    csv_files = sorted(d.glob("*.csv"))
    if not csv_files:
        csv_files = sorted(d.rglob("*.csv"))
    if not csv_files:
        return json.dumps({
            "status": "failed",
            "error": f"目录下没有 CSV 文件: {data_dir}",
        }, ensure_ascii=False)

    stations = _inspect_radar_stations(csv_files, source_timezone)
    if not stations:
        return json.dumps({
            "status": "failed",
            "error": "无法从 CSV 文件名和元数据识别任何雷达站点",
            "hint": f"CSV 文件数: {len(csv_files)}",
        }, ensure_ascii=False)

    if len(stations) > 1 and any((station_lat, station_lon, station_alt)):
        return json.dumps({
            "status": "failed",
            "error": "多站点目录不能使用一组 station_lat/station_lon/station_alt 覆盖全部站点",
            "hint": "请保留 CSV 中的各站点元数据，或改为传入单站点目录。",
            "station_count": len(stations),
            "stations": stations,
        }, ensure_ascii=False)

    if len(stations) == 1:
        station = stations[0]
        if station_lat:
            station["lat"] = float(station_lat)
        if station_lon:
            station["lon"] = float(station_lon)
        if station_alt:
            station["alt"] = float(station_alt)
        if not station.get("lat") or not station.get("lon"):
            return json.dumps({
                "status": "failed",
                "error": "无法确定站点经纬度，请检查 CSV 元数据或显式传入站点位置",
                "station": station,
            }, ensure_ascii=False)

    # 检查 data_dir 是否在默认目录下，处理 copy_to_default
    root = Path(__file__).resolve().parents[3]
    default_radar_dir = root / "data" / "sources" / "radar_csv"
    resolved_data_dir = data_dir

    if copy_to_default:
        if not str(Path(data_dir).resolve()).startswith(str(default_radar_dir.resolve())):
            import shutil
            default_radar_dir.mkdir(parents=True, exist_ok=True)
            for f in csv_files:
                station, date = _parse_station_date_from_name(f.name)
                target_dir = default_radar_dir / station / date
                target_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(f), str(target_dir / f.name))
            resolved_data_dir = str(default_radar_dir)
            # 重扫 target dir 中的 CSV
            csv_files = sorted(default_radar_dir.rglob("*.csv"))

    # 注册到用户源列表（覆盖更新）
    from app.data_sources.registry import register_source, inspect_source

    station_summary = (
        f"{stations[0]['station_id']} @ "
        f"({stations[0].get('lat')}, {stations[0].get('lon')}, {stations[0].get('alt')}m)"
        if len(stations) == 1
        else f"{len(stations)} 个 CDWL 站点"
    )
    source_info = {
        "name": "CDWL Laser Radar",
        "data_type": "radar",
        "handler": "radar.cdwl",
        "category": "local",
        "description": f"CDWL 激光雷达 PPI 扇面数据：{station_summary}",
        "capabilities": ["ppi_to_obs", "wind_profile", "radar_validation"],
        "parameters": {
            "data_dir": {"type": "string", "required": True, "default": resolved_data_dir},
            "source_timezone": {
                "type": "string",
                "required": False,
                "default": source_timezone,
            },
        },
    }
    if len(stations) == 1:
        source_info["parameters"].update({
            "station_lat": {
                "type": "float",
                "required": False,
                "default": stations[0].get("lat") or 0,
            },
            "station_lon": {
                "type": "float",
                "required": False,
                "default": stations[0].get("lon") or 0,
            },
            "station_alt": {
                "type": "float",
                "required": False,
                "default": stations[0].get("alt") or 0,
            },
        })

    # 检查是否已存在内置源
    existing = inspect_source("cdwl")
    if existing and existing.get("data_type") in ("radar",):
        # 内置源不可覆盖，但路径在 params 里已足够
        pass
    else:
        register_source("cdwl", source_info, overwrite=True)

    # 构建返回消息（包含路径建议）
    hints = [
        "根据当前案例的空间范围、UTC 时段和用户选择筛选站点后，再调用 "
        "convert_radar_to_obs；多站点目录不要默认选择第一个站点"
    ]
    is_in_default = str(Path(resolved_data_dir).resolve()).startswith(str(default_radar_dir.resolve()))
    if not is_in_default and not copy_to_default:
        hints.append(
            f"建议将数据复制到 {default_radar_dir} 统一管理，"
            f"可使用 register_radar_source 的 copy_to_default=True 参数一键复制"
        )

    return json.dumps({
        "status": "ok",
        "message": (
            f"雷达数据源已就绪: {len(csv_files)} 个 CSV 文件、"
            f"{len(stations)} 个站点"
        ),
        "station_count": len(stations),
        "stations": stations,
        "station": stations[0] if len(stations) == 1 else None,
        "data_dir": resolved_data_dir,
        "source_timezone": source_timezone,
        "copied_to_default": copy_to_default and resolved_data_dir != data_dir,
        "hints": hints,
    }, ensure_ascii=False)


# ── 工具 2. 转换雷达数据为 WRF 观测格式 ────────────────────────────────

CONVERT_RADAR_SCHEMA = {
    "type": "object",
    "properties": {
        "data_dir": {
            "type": "string",
            "description": "CDWL 雷达 CSV 文件所在目录（与 register 时一致）",
        },
        "output_dir": {
            "type": "string",
            "description": "输出目录；留空且提供生命周期 ID 时写入当前 SimulationCase 目录",
        },
        "project_id": {
            "type": "string",
            "description": "Project ID，可选；与 conversation_id、simulation_case_id 一起用于自动选择输出目录",
        },
        "conversation_id": {
            "type": "string",
            "description": "Conversation ID，可选",
        },
        "simulation_case_id": {
            "type": "string",
            "description": "SimulationCase ID，可选",
        },
        "workflow_step_id": {
            "type": "string",
            "description": "WorkflowStep ID，可选；由 Runtime 自动注入，用于关联雷达产物",
        },
        "station_lat": {
            "type": "number",
            "description": "站点纬度（覆盖自动读取值）",
        },
        "station_lon": {
            "type": "number",
            "description": "站点经度",
        },
        "station_alt": {
            "type": "number",
            "description": "站点海拔",
        },
        "height_interval": {
            "type": "integer",
            "description": "高度层间隔（m），默认 50",
        },
        "max_height": {
            "type": "integer",
            "description": "最大高度（m），默认 500",
        },
        "time_start": {
            "type": "string",
            "description": "需要转换和校验的 UTC 起始时间，如 2026-05-22T12:00:00；不传时尝试从当前 SimulationCase 推断",
        },
        "time_end": {
            "type": "string",
            "description": "需要转换和校验的 UTC 结束时间，如 2026-05-22T15:00:00；不传时尝试从当前 SimulationCase 推断",
        },
        "source_timezone": {
            "type": "string",
            "description": "CSV 文件名时间戳所用时区，默认 Asia/Shanghai；与模拟时区相互独立",
        },
        "station_ids": {
            "type": "array",
            "items": {"type": "string"},
            "description": "可选站点 ID 列表；不传时处理 data_dir 下所有站点",
        },
        "domain_bbox": {
            "type": "array",
            "items": {"type": "number"},
            "minItems": 4,
            "maxItems": 4,
            "description": "可选空间筛选范围 [south, west, north, east]；不传时不按空间删除站点",
        },
    },
    "required": ["data_dir"],
}


@tool(name="convert_radar_to_obs", show_result=True)
@log_tool("转换雷达→OBS")
def _handle_convert_radar_to_obs(
    data_dir: str,
    output_dir: str = "",
    project_id: str = "",
    conversation_id: str = "",
    simulation_case_id: str = "",
    workflow_step_id: str = "",
    station_lat: float = 0,
    station_lon: float = 0,
    station_alt: float = 0,
    height_interval: int = 50,
    max_height: int = 500,
    time_start: str = "",
    time_end: str = "",
    source_timezone: str = "Asia/Shanghai",
    station_ids: list[str] | None = None,
    domain_bbox: list[float] | None = None,
) -> str:
    """将 CDWL 雷达 CSV 数据转换为风廓线中间格式。

    data_dir 可指向单站点目录或多站点根目录。多站点场景可通过 station_ids
    和 domain_bbox 通用筛选；不传筛选条件时处理目录内全部站点。
    source_timezone 只解释 CSV 文件名时间，不改变用户模拟时段。

    转换后的 .obs 文件供 WPAgent 在 WPS 完成后生成 WRF ``OBS_DOMAIN``。
    它不是 WRF 可直接读取的文件。

    输出:
      - radar_*.obs: WPAgent 固定宽度风廓线中间文件
      - radar_metadata.json: 转换元数据
    """
    # info("[tool calling]: convert_radar_to_obs")
    # 确定输出目录。只要处于 SimulationCase 生命周期内，就强制写到当前
    # case 的 artifact 目录，避免 LLM 传入旧 data/cases 路径导致产物漂移。
    root = Path(__file__).resolve().parents[3]
    case_dir: Path | None = None
    if project_id and conversation_id and simulation_case_id:
        case_dir = (
            root
            / "data"
            / "projects"
            / project_id
            / "conversations"
            / conversation_id
            / "simulation_cases"
            / simulation_case_id
        )
        output_dir = str(case_dir / "artifacts" / "radar_obs")
    elif not output_dir:
        from app.data_sources.registry import resolve_target_dir
        output_dir = resolve_target_dir("cdwl")
        if not output_dir:
            output_dir = str(root / "data" / "sources" / "radar")

    out = Path(output_dir)
    inferred_start, inferred_end = _infer_case_time_window(
        case_dir or out, prefer_target_time=True
    )
    required_start = _parse_optional_datetime(time_start) or inferred_start
    required_end = _parse_optional_datetime(time_end) or inferred_end
    preflight = _preflight_radar_conversion(
        data_dir=data_dir,
        source_timezone=source_timezone,
        station_ids=station_ids or [],
        domain_bbox=domain_bbox or [],
        required_start=required_start,
        required_end=required_end,
    )
    if not preflight["ok"]:
        return json.dumps({
            "status": "failed",
            "error": "雷达原始数据不能完整覆盖当前 FDDA 时段，已在转换前停止。",
            "reason": preflight["reason"],
            "preflight": preflight,
            "hint": (
                "请补充缺失时段的数据、缩短模拟／同化时段，或由用户明确取消雷达融合；"
                "不得混入目标时段之外的数据。"
            ),
        }, ensure_ascii=False)

    out.mkdir(parents=True, exist_ok=True)

    from app.data_sources.registry import fetch_data

    params = {
        "data_dir": data_dir,
        "height_interval": height_interval,
        "max_height": max_height,
        "source_timezone": source_timezone,
        "station_ids": station_ids or [],
        "domain_bbox": domain_bbox or [],
        "_progress_callback": _radar_conversion_progress,
    }
    if station_lat:
        params["station_lat"] = station_lat
    if station_lon:
        params["station_lon"] = station_lon
    if station_alt:
        params["station_alt"] = station_alt
    if required_start:
        params["time_start"] = required_start.isoformat()
    if required_end:
        params["time_end"] = required_end.isoformat()

    result = fetch_data("cdwl", params, str(out))

    if result.status == "failed":
        return json.dumps({
            "status": "failed",
            "error": result.message,
            "errors": result.errors,
        }, ensure_ascii=False)

    coverage = _evaluate_time_coverage(
        result.data.get("time_range", {}),
        required_start=required_start,
        required_end=required_end,
    )
    station_coverages = [
        {
            "station_id": station.get("station_id"),
            **_evaluate_time_coverage(
                station.get("time_range", {}),
                required_start=required_start,
                required_end=required_end,
            ),
        }
        for station in result.data.get("stations", [])
    ]
    if not coverage["ok"]:
        _remove_generated_radar_files(result.files)
        return json.dumps({
            "status": "failed",
            "error": "雷达 .obs 时间覆盖不足，不能作为当前 FDDA 输入。",
            "coverage": coverage,
            "station_coverages": station_coverages,
            "output_dir": str(out),
            "files": result.files,
            "data": result.data,
            "hint": "请重新转换覆盖目标时段的原始 CSV；不要使用历史 .obs 作为本次 FDDA 输入。",
        }, ensure_ascii=False)

    artifact_id = ""
    obs_paths = [
        Path(str(file_path)).resolve()
        for file_path in result.files
        if Path(str(file_path)).suffix.lower() == ".obs"
    ]
    if project_id and conversation_id and simulation_case_id and obs_paths:
        artifact = register_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            name="CDWL radar observations for FDDA",
            description="CDWL 雷达 CSV 转换得到的 WRF FDDA 观测输入。",
            artifact_type="radar_obs",
            workflow_step_id=workflow_step_id or None,
            locations=[
                {"kind": "local_file", "path": str(path)}
                for path in obs_paths
            ],
            lifecycle_status="available",
            source={"tool": "convert_radar_to_obs"},
            metadata={
                "coverage": coverage,
                "station_count": result.data.get("station_count", len(obs_paths)),
                "stations": result.data.get("stations", []),
                "station_coverages": station_coverages,
                "source_timezone": source_timezone,
                "filters": result.data.get("filters", {}),
            },
        )
        artifact_id = artifact.artifact_id
        info(
            "[ARTIFACT] action=registered type=radar_obs "
            f"artifact_id={artifact_id} files={len(obs_paths)}"
        )

    return json.dumps({
        "status": "ok",
        "message": result.message,
        "output_dir": str(out),
        "files": result.files,
        "data": result.data,
        "coverage": coverage,
        "station_coverages": station_coverages,
        "artifact_id": artifact_id,
        "hint": (
            "转换完成并已登记为当前案例的 radar_obs Artifact。run_wrf 会自动把它复制到本次 "
            "SoftwareRun 的配置快照目录，供 WPS 后续生成并校验 WRF OBS_DOMAIN。"
        ),
    }, ensure_ascii=False)


# ── 辅助函数 ───────────────────────────────────────────────────────────

def _safe_float(v: str) -> float | None:
    try:
        return float(v.strip())
    except (ValueError, AttributeError):
        return None


def _read_station_metadata(csv_path: Path) -> dict[str, float | None]:
    """从一个 CSV 的元数据行读取站点位置。"""
    lat = lon = alt = None
    try:
        with open(csv_path, encoding="utf-8-sig") as fh:
            for line in fh:
                if "纬度" not in line and "经度" not in line:
                    continue
                for part in line.strip().split(","):
                    if "纬度:" in part:
                        lat = _safe_float(part.split(":", 1)[1])
                    elif "经度:" in part:
                        lon = _safe_float(part.split(":", 1)[1])
                    elif "海拔:" in part:
                        alt = _safe_float(part.split(":", 1)[1])
                break
    except Exception:
        pass
    return {"lat": lat, "lon": lon, "alt": alt}


def _inspect_radar_stations(
    csv_files: list[Path],
    source_timezone: str,
) -> list[dict[str, Any]]:
    """汇总目录中的全部站点，不用第一个文件代表整个数据集。"""
    from app.data_sources.handlers.radar.timezone_utils import (
        parse_radar_filename_timestamp,
    )

    groups: dict[str, dict[str, Any]] = {}
    for csv_path in csv_files:
        station_id, _ = _parse_station_date_from_name(csv_path.name)
        group = groups.setdefault(
            station_id,
            {
                "station_id": station_id,
                "file_count": 0,
                "first_file": csv_path,
                "source_time_start": None,
                "source_time_end": None,
                "utc_time_start": None,
                "utc_time_end": None,
                "utc_dates": set(),
                "utc_date_ranges": {},
            },
        )
        group["file_count"] += 1
        try:
            utc_time, source_time, _ = parse_radar_filename_timestamp(
                csv_path.name,
                source_tz=source_timezone,
            )
        except ValueError:
            continue
        for prefix, value in (("source", source_time), ("utc", utc_time)):
            start_key = f"{prefix}_time_start"
            end_key = f"{prefix}_time_end"
            if group[start_key] is None or value < group[start_key]:
                group[start_key] = value
            if group[end_key] is None or value > group[end_key]:
                group[end_key] = value
        group["utc_dates"].add(utc_time.date().isoformat())
        utc_date = utc_time.date().isoformat()
        date_range = group["utc_date_ranges"].setdefault(
            utc_date,
            {"start": utc_time, "end": utc_time},
        )
        if utc_time < date_range["start"]:
            date_range["start"] = utc_time
        if utc_time > date_range["end"]:
            date_range["end"] = utc_time

    stations = []
    for station_id, group in sorted(groups.items()):
        metadata = _read_station_metadata(group.pop("first_file"))
        stations.append({
            "station_id": station_id,
            **metadata,
            "file_count": group["file_count"],
            "source_timezone": source_timezone,
            "source_time_start": (
                group["source_time_start"].isoformat()
                if group["source_time_start"] else None
            ),
            "source_time_end": (
                group["source_time_end"].isoformat()
                if group["source_time_end"] else None
            ),
            "utc_time_start": (
                group["utc_time_start"].isoformat()
                if group["utc_time_start"] else None
            ),
            "utc_time_end": (
                group["utc_time_end"].isoformat()
                if group["utc_time_end"] else None
            ),
            "utc_dates": sorted(group["utc_dates"]),
            "utc_date_ranges": {
                date_text: {
                    "start": values["start"].isoformat(),
                    "end": values["end"].isoformat(),
                }
                for date_text, values in sorted(
                    group["utc_date_ranges"].items()
                )
            },
        })
    return stations


def _preflight_radar_conversion(
    *,
    data_dir: str,
    source_timezone: str,
    station_ids: list[str],
    domain_bbox: list[float],
    required_start: datetime | None,
    required_end: datetime | None,
) -> dict[str, Any]:
    """转换前用文件名和站点元数据检查空间、日期和边界覆盖。"""
    source_dir = Path(data_dir)
    if not source_dir.exists() or not source_dir.is_dir():
        return {
            "ok": False,
            "reason": "source_directory_missing",
            "data_dir": data_dir,
        }

    csv_files = sorted(source_dir.glob("*.csv"))
    if not csv_files:
        csv_files = sorted(source_dir.rglob("*.csv"))
    if not csv_files:
        return {
            "ok": False,
            "reason": "no_csv_files",
            "data_dir": data_dir,
        }

    stations = _inspect_radar_stations(csv_files, source_timezone)
    requested_ids = {
        str(station_id).strip()
        for station_id in station_ids
        if str(station_id).strip()
    }
    known_ids = {str(station["station_id"]) for station in stations}
    unknown_ids = sorted(requested_ids - known_ids)
    if unknown_ids:
        return {
            "ok": False,
            "reason": "unknown_station_ids",
            "unknown_station_ids": unknown_ids,
            "known_station_ids": sorted(known_ids),
        }

    bbox = _parse_domain_bbox(domain_bbox)
    if domain_bbox and bbox is None:
        return {
            "ok": False,
            "reason": "invalid_domain_bbox",
            "domain_bbox": domain_bbox,
            "expected_order": ["south", "west", "north", "east"],
        }

    requested_dates = _utc_dates_in_range(required_start, required_end)
    requested_date_set = set(requested_dates)
    selected = []
    excluded_by_space = []
    excluded_by_time = []
    for station in stations:
        station_id = str(station["station_id"])
        if requested_ids and station_id not in requested_ids:
            continue
        if bbox and not _station_inside_bbox(station, bbox):
            excluded_by_space.append(station_id)
            continue
        if (
            not requested_ids
            and requested_date_set
            and not requested_date_set.intersection(station.get("utc_dates", []))
        ):
            excluded_by_time.append(station_id)
            continue
        selected.append(station)

    if not selected:
        return {
            "ok": False,
            "reason": "no_station_matches_filters",
            "requested_station_ids": sorted(requested_ids),
            "excluded_by_space": excluded_by_space,
            "excluded_by_time": excluded_by_time,
            "domain_bbox": list(bbox) if bbox else None,
        }

    all_combined_dates = sorted({
        date_text
        for station in selected
        for date_text in station.get("utc_dates", [])
    })
    if requested_dates:
        combined_dates = sorted(
            set(all_combined_dates) & set(requested_dates)
        )
        ignored_dates = sorted(
            set(all_combined_dates) - set(requested_dates)
        )
    else:
        combined_dates = all_combined_dates
        ignored_dates = []
    missing_dates = sorted(set(requested_dates) - set(combined_dates))
    available_starts = []
    available_ends = []
    for station in selected:
        relevant_ranges = _relevant_station_date_ranges(
            station,
            requested_date_set,
        )
        available_starts.extend(
            _parse_optional_datetime(str(values.get("start") or ""))
            for values in relevant_ranges
        )
        available_ends.extend(
            _parse_optional_datetime(str(values.get("end") or ""))
            for values in relevant_ranges
        )
    available_starts = [value for value in available_starts if value]
    available_ends = [value for value in available_ends if value]
    overall_range = {
        "start": min(available_starts).isoformat() if available_starts else None,
        "end": max(available_ends).isoformat() if available_ends else None,
    }
    coverage = _evaluate_time_coverage(
        overall_range,
        required_start=required_start,
        required_end=required_end,
    )
    if missing_dates:
        coverage["problems"].append("missing_utc_dates")
        coverage["ok"] = False
    coverage["requested_utc_dates"] = requested_dates
    coverage["available_utc_dates"] = combined_dates
    coverage["missing_utc_dates"] = missing_dates
    coverage["ignored_outside_target_utc_dates"] = ignored_dates

    station_coverages = []
    for station in selected:
        relevant_ranges = _relevant_station_date_ranges(
            station,
            requested_date_set,
        )
        station_starts = [
            _parse_optional_datetime(str(values.get("start") or ""))
            for values in relevant_ranges
        ]
        station_ends = [
            _parse_optional_datetime(str(values.get("end") or ""))
            for values in relevant_ranges
        ]
        station_starts = [value for value in station_starts if value]
        station_ends = [value for value in station_ends if value]
        station_range = {
            "start": min(station_starts).isoformat() if station_starts else None,
            "end": max(station_ends).isoformat() if station_ends else None,
        }
        station_coverage = _evaluate_time_coverage(
            station_range,
            required_start=required_start,
            required_end=required_end,
        )
        station_dates = set(station.get("utc_dates", []))
        relevant_station_dates = (
            sorted(station_dates & set(requested_dates))
            if requested_dates else sorted(station_dates)
        )
        station_missing_dates = sorted(
            set(requested_dates) - set(relevant_station_dates)
        )
        station_coverage["available_utc_dates"] = relevant_station_dates
        station_coverage["missing_utc_dates"] = station_missing_dates
        station_coverage["ignored_outside_target_utc_dates"] = sorted(
            station_dates - set(relevant_station_dates)
        )
        station_coverages.append({
            "station_id": station["station_id"],
            **station_coverage,
        })

    return {
        "ok": coverage["ok"],
        "reason": "ready" if coverage["ok"] else "time_coverage_insufficient",
        "source_timezone": source_timezone,
        "csv_file_count": len(csv_files),
        "selected_station_ids": [
            station["station_id"] for station in selected
        ],
        "excluded_by_space": excluded_by_space,
        "excluded_by_time": excluded_by_time,
        "domain_bbox": list(bbox) if bbox else None,
        "coverage": coverage,
        "station_coverages": station_coverages,
    }


def _relevant_station_date_ranges(
    station: dict[str, Any],
    requested_dates: set[str],
) -> list[dict[str, str]]:
    """取目标日期内的站点时间边界，避免其他月份扩大覆盖范围。"""
    ranges = station.get("utc_date_ranges", {})
    if not isinstance(ranges, dict):
        return []
    if not requested_dates:
        return [
            values for values in ranges.values()
            if isinstance(values, dict)
        ]
    return [
        values
        for date_text, values in ranges.items()
        if date_text in requested_dates and isinstance(values, dict)
    ]


def _parse_domain_bbox(
    value: list[float],
) -> tuple[float, float, float, float] | None:
    """验证通用边界框参数的顺序和值域。"""
    if not value:
        return None
    if len(value) != 4:
        return None
    try:
        south, west, north, east = (float(item) for item in value)
    except (TypeError, ValueError):
        return None
    if not (-90 <= south <= north <= 90):
        return None
    if not (-180 <= west <= east <= 180):
        return None
    return south, west, north, east


def _station_inside_bbox(
    station: dict[str, Any],
    bbox: tuple[float, float, float, float],
) -> bool:
    """判断站点元数据是否位于边界框内。"""
    lat = station.get("lat")
    lon = station.get("lon")
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        return False
    south, west, north, east = bbox
    return south <= float(lat) <= north and west <= float(lon) <= east


def _utc_dates_in_range(
    required_start: datetime | None,
    required_end: datetime | None,
) -> list[str]:
    """列出闭区间涉及的 UTC 日期，用于发现整日数据缺口。"""
    if not required_start or not required_end or required_end < required_start:
        return []
    dates = []
    current = required_start.date()
    end_date = required_end.date()
    while current <= end_date:
        dates.append(current.isoformat())
        current += timedelta(days=1)
    return dates


def _remove_generated_radar_files(files: list[str]) -> None:
    """覆盖校验失败时删除本次转换产生的文件。"""
    for file_path in files:
        path = Path(str(file_path))
        if path.suffix.lower() != ".obs" and path.name != "radar_metadata.json":
            continue
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _radar_conversion_progress(processed: int, total: int) -> None:
    """输出批量雷达转换进度。"""
    percent = processed / total * 100 if total else 100.0
    info(
        "[RADAR] action=convert "
        f"progress={percent:.1f}% files={processed}/{total}"
    )


def _parse_station_date_from_name(filename: str) -> tuple[str, str]:
    """从 CDWL 文件名解析站点和日期，失败时落到 unknown 目录。"""
    match = re.search(r"RADAR_Z_RADR_I_(.*?)_(\d{8})\d{6}_", filename)
    if not match:
        return "unknown", "unknown_date"
    station = re.sub(r"[^A-Za-z0-9_.-]+", "_", match.group(1)).strip("_")
    return station or "unknown", match.group(2)


def _parse_optional_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip().replace("Z", "").replace(" UTC", "")
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y%m%d_%H%M%S", "%Y%m%d%H%M%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _infer_case_time_window(case_dir: Path, prefer_target_time: bool = True) -> tuple[datetime | None, datetime | None]:
    case_json = case_dir / "case.json"
    if not case_json.exists():
        return None, None
    try:
        case_data = json.loads(case_json.read_text(encoding="utf-8"))
    except Exception:
        return None, None
    metadata = case_data.get("metadata", {})
    keys = ["target_time", "simulation_time"] if prefer_target_time else ["simulation_time", "target_time"]
    for key in keys:
        text = str(metadata.get(key) or "")
        start, end = _parse_time_range_text(text)
        if start and end:
            timezone_name = _find_time_range_timezone(metadata, key, text)
            if timezone_name:
                return (
                    _naive_time_to_utc(start, timezone_name),
                    _naive_time_to_utc(end, timezone_name),
                )
    return None, None


def _parse_time_range_text(text: str) -> tuple[datetime | None, datetime | None]:
    if not text:
        return None, None
    cleaned = text.replace("UTC", "").strip()
    match = re.search(
        r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})(?::\d{2})?\s*[-–]\s*(?:(\d{4}-\d{2}-\d{2})[ T])?(\d{2}:\d{2})(?::\d{2})?",
        cleaned,
    )
    if not match:
        return None, None
    start_date, start_time, end_date, end_time = match.groups()
    end_date = end_date or start_date
    return (
        _parse_optional_datetime(f"{start_date}T{start_time}:00"),
        _parse_optional_datetime(f"{end_date}T{end_time}:00"),
    )


def _find_time_range_timezone(
    metadata: dict,
    key: str,
    text: str,
) -> str | None:
    """查找已明确记录的时区；没有依据时拒绝猜测。"""
    explicit = (
        metadata.get(f"{key}_timezone")
        or metadata.get("target_timezone")
    )
    if explicit:
        return str(explicit).strip()

    upper = text.upper()
    offset_match = re.search(r"UTC\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?", upper)
    if offset_match:
        sign = 1 if offset_match.group(1) == "+" else -1
        hours = int(offset_match.group(2))
        minutes = int(offset_match.group(3) or 0)
        total_minutes = sign * (hours * 60 + minutes)
        return f"UTC_OFFSET_MINUTES:{total_minutes}"
    if re.search(r"\bUTC\b", upper):
        return "UTC"
    if "北京时间" in text or "BJT" in upper:
        return "Asia/Shanghai"
    return None


def _naive_time_to_utc(value: datetime, timezone_name: str) -> datetime:
    """把带有明确时区语义的本地无时区时间转换为 UTC 无时区时间。"""
    normalized = timezone_name.strip()
    upper = normalized.upper()
    if upper == "UTC":
        return value
    if normalized.startswith("UTC_OFFSET_MINUTES:"):
        offset_minutes = int(normalized.split(":", 1)[1])
        return value - timedelta(minutes=offset_minutes)
    offset_match = re.fullmatch(
        r"UTC\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?",
        upper,
    )
    if offset_match:
        sign = 1 if offset_match.group(1) == "+" else -1
        hours = int(offset_match.group(2))
        minutes = int(offset_match.group(3) or 0)
        return value - timedelta(minutes=sign * (hours * 60 + minutes))
    if upper in {"BJT", "BJ", "CST"} or normalized == "北京时间":
        normalized = "Asia/Shanghai"

    from app.data_sources.handlers.radar.timezone_utils import _resolve_offset

    return value - _resolve_offset(normalized)


def _evaluate_time_coverage(
    time_range: dict,
    required_start: datetime | None,
    required_end: datetime | None,
) -> dict:
    data_start = _parse_optional_datetime(str(time_range.get("start") or ""))
    data_end = _parse_optional_datetime(str(time_range.get("end") or ""))
    tolerance = timedelta(minutes=15)
    problems = []
    if required_start and data_start and data_start > required_start + tolerance:
        problems.append("start_after_required")
    if required_end and data_end and data_end < required_end - tolerance:
        problems.append("end_before_required")
    if (required_start or required_end) and (not data_start or not data_end):
        problems.append("missing_output_time_range")
    return {
        "ok": not problems,
        "problems": problems,
        "required_start": required_start.isoformat() if required_start else None,
        "required_end": required_end.isoformat() if required_end else None,
        "data_start": data_start.isoformat() if data_start else None,
        "data_end": data_end.isoformat() if data_end else None,
        "tolerance_minutes": int(tolerance.total_seconds() // 60),
    }


# ── 导出 ──────────────────────────────────────────────────────────────

RADAR_TOOLS = [
    _handle_register_radar_source,
    _handle_convert_radar_to_obs,
]
