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
) -> str:
    """注册 CDWL 激光雷达数据源。

    用户有雷达数据时，先调用此工具注册数据目录和站址信息。
    注册成功后即可调用 convert_radar_to_obs 进行格式转换。

    此工具会：
    1. 验证 data_dir 是否存在且包含 CSV 文件
    2. 尝试验证站址信息（从 CSV 元数据行自动读取或用户指定）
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

    # 尝试从第一个 CSV 读取站址
    meta_lat, meta_lon, meta_alt = None, None, None
    try:
        with open(csv_files[0], encoding="utf-8-sig") as fh:
            for line in fh:
                if "纬度:" in line or "纬度" in line:
                    parts = line.strip().split(",")
                    for p in parts:
                        if "纬度:" in p:
                            meta_lat = _safe_float(p.split(":")[1])
                        elif "经度:" in p:
                            meta_lon = _safe_float(p.split(":")[1])
                        elif "海拔:" in p:
                            meta_alt = _safe_float(p.split(":")[1])
                    break
    except Exception:
        pass

    lat = station_lat or meta_lat or 0
    lon = station_lon or meta_lon or 0
    alt = station_alt or meta_alt or 0

    if not lat or not lon:
        return json.dumps({
            "status": "failed",
            "error": "无法确定站点经纬度。从 CSV 元数据读取失败，请显式传入 station_lat/station_lon",
            "hint": f"CSV 文件数: {len(csv_files)}, 尝试读取元数据: lat={meta_lat}, lon={meta_lon}",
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

    info = {
        "name": "CDWL Laser Radar",
        "data_type": "radar",
        "handler": "radar.cdwl",
        "category": "local",
        "description": f"CDWL 激光雷达 PPI 扇面数据 @ ({lat}, {lon}, {alt}m)",
        "capabilities": ["ppi_to_obs", "wind_profile", "radar_validation"],
        "parameters": {
            "data_dir": {"type": "string", "required": True, "default": resolved_data_dir},
            "station_lat": {"type": "float", "required": False, "default": lat},
            "station_lon": {"type": "float", "required": False, "default": lon},
            "station_alt": {"type": "float", "required": False, "default": alt},
        },
    }

    # 检查是否已存在内置源
    existing = inspect_source("cdwl")
    if existing and existing.get("data_type") in ("radar",):
        # 内置源不可覆盖，但路径在 params 里已足够
        pass
    else:
        register_source("cdwl", info, overwrite=True)

    # 构建返回消息（包含路径建议）
    hints = ["接下来请调用 convert_radar_to_obs 将数据转换为 WRF 观测格式"]
    is_in_default = str(Path(resolved_data_dir).resolve()).startswith(str(default_radar_dir.resolve()))
    if not is_in_default and not copy_to_default:
        hints.append(
            f"建议将数据复制到 {default_radar_dir} 统一管理，"
            f"可使用 register_radar_source 的 copy_to_default=True 参数一键复制"
        )

    return json.dumps({
        "status": "ok",
        "message": f"雷达数据源已就绪: {len(csv_files)} 个 CSV 文件",
        "station": {"lat": lat, "lon": lon, "alt": alt},
        "data_dir": resolved_data_dir,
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
) -> str:
    """将 CDWL 雷达 CSV 数据转换为风廓线中间格式。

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
    out.mkdir(parents=True, exist_ok=True)

    inferred_start, inferred_end = _infer_case_time_window(
        case_dir or out, prefer_target_time=True
    )
    required_start = _parse_optional_datetime(time_start) or inferred_start
    required_end = _parse_optional_datetime(time_end) or inferred_end

    from app.data_sources.registry import fetch_data

    params = {
        "data_dir": data_dir,
        "height_interval": height_interval,
        "max_height": max_height,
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
    if not coverage["ok"]:
        return json.dumps({
            "status": "failed",
            "error": "雷达 .obs 时间覆盖不足，不能作为当前 FDDA 输入。",
            "coverage": coverage,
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
        station = result.data.get("station", {})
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
                "station_lat": station_lat or station.get("lat"),
                "station_lon": station_lon or station.get("lon"),
                "station_alt": station_alt or station.get("alt"),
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
        start, end = _parse_time_range_text(str(metadata.get(key) or ""))
        if start and end:
            return start, end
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
