"""雷达数据工具 — 注册和使用 CDWL 激光雷达数据。

工具:
  register_radar_source: 注册雷达数据源（指定数据目录和站址信息）
  convert_radar_to_obs:  将雷达 CSV 转换为 WPAgent 风廓线中间格式
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from agno.tools import tool
from agent.output import log_tool


# ── 工具 1. 注册雷达数据源 ─────────────────────────────────────────────

REGISTER_RADAR_SCHEMA = {
    "type": "object",
    "properties": {
        "data_dir": {
            "type": "string",
            "description": "CDWL 雷达 CSV 文件所在目录（如 E:/下载/radar_csv/209-1）",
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
            "description": "是否将数据复制到 data/sources/radar/ 默认目录（推荐，方便系统管理）",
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
    # 验证目录
    d = Path(data_dir)
    if not d.exists() or not d.is_dir():
        return json.dumps({
            "status": "failed",
            "error": f"目录不存在: {data_dir}",
        }, ensure_ascii=False)

    csv_files = list(d.glob("*.csv"))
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
    root = Path(__file__).resolve().parents[2]
    default_radar_dir = root / "data" / "sources" / "radar"
    resolved_data_dir = data_dir

    if copy_to_default:
        if not str(Path(data_dir).resolve()).startswith(str(default_radar_dir.resolve())):
            import shutil
            default_radar_dir.mkdir(parents=True, exist_ok=True)
            for f in csv_files:
                shutil.copy2(str(f), str(default_radar_dir))
            resolved_data_dir = str(default_radar_dir)
            # 重扫 target dir 中的 CSV
            csv_files = list(default_radar_dir.glob("*.csv"))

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
            "description": "输出目录（默认: data/radar/obs/）",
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
    },
    "required": ["data_dir"],
}


@tool(name="convert_radar_to_obs", show_result=True)
@log_tool("转换雷达→OBS")
def _handle_convert_radar_to_obs(
    data_dir: str,
    output_dir: str = "",
    station_lat: float = 0,
    station_lon: float = 0,
    station_alt: float = 0,
    height_interval: int = 50,
    max_height: int = 500,
) -> str:
    """将 CDWL 雷达 CSV 数据转换为风廓线中间格式。

    转换后的 .obs 文件供 WPAgent 在 WPS 完成后生成 WRF ``OBS_DOMAIN``。
    它不是 WRF 可直接读取的文件。

    输出:
      - radar_*.obs: WPAgent 固定宽度风廓线中间文件
      - radar_metadata.json: 转换元数据
    """
    # 确定输出目录（默认用 resolve_target_dir 解析到 data/sources/radar/）
    if not output_dir:
        from app.data_sources.registry import resolve_target_dir
        output_dir = resolve_target_dir("cdwl")
        if not output_dir:
            root = Path(__file__).resolve().parents[2]
            output_dir = str(root / "data" / "sources" / "radar")

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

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

    result = fetch_data("cdwl", params, str(out))

    if result.status == "failed":
        return json.dumps({
            "status": "failed",
            "error": result.message,
            "errors": result.errors,
        }, ensure_ascii=False)

    return json.dumps({
        "status": "ok",
        "message": result.message,
        "files": result.files,
        "data": result.data,
        "hint": (
            "转换完成。请将 output_dir 放在当前 config_dir 下；run_wrf 会在 WPS "
            "完成后使用对应 met_em 自动生成并校验 WRF OBS_DOMAIN。"
        ),
    }, ensure_ascii=False)


# ── 辅助函数 ───────────────────────────────────────────────────────────

def _safe_float(v: str) -> float | None:
    try:
        return float(v.strip())
    except (ValueError, AttributeError):
        return None


# ── 导出 ──────────────────────────────────────────────────────────────

RADAR_TOOLS = [
    _handle_register_radar_source,
    _handle_convert_radar_to_obs,
]
