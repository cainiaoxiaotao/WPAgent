"""数据源注册表工具 — 统一的源查询、获取和注册接口。

替代原来的 download_dem_srtm / download_landuse_esri / download_building_osm 等
专用工具，通过注册表自动路由到对应 handler。
"""

from __future__ import annotations

from agent.output import info
import json

from agno.tools import tool
from agent.output import log_tool


# ── 工具 1. 列出数据源 ────────────────────────────────────────────

LIST_SOURCES_SCHEMA = {
    "type": "object",
    "properties": {
        "data_type": {
            "type": "string",
            "description": "过滤类型: building / terrain / landuse / wrf_input，不传则返回全部",
        },
    },
    "required": [],
}


@tool(name="list_sources", show_result=True)
@log_tool("列出数据源")
def _handle_list_sources(data_type: str = "") -> str:
    """列出所有可用数据源，可选按 data_type 过滤。

    返回每个源的 id / name / description / category / data_type / capabilities，
    方便用户选择需要的数据源。
    """
    # info("[tool calling]: list_sources")
    from app.data_sources.registry import list_sources

    try:
        dt = data_type.strip() if data_type else None
        sources = list_sources(data_type=dt)
        return json.dumps({
            "status": "ok",
            "total": len(sources),
            "sources": sources,
        }, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)}, ensure_ascii=False)


# ── 工具 2. 查看数据源详情 ──────────────────────────────────────────

INSPECT_SOURCE_SCHEMA = {
    "type": "object",
    "properties": {
        "source_id": {
            "type": "string",
            "description": "数据源 ID，如 osm / srtm / esri / era5 / gfs",
        },
    },
    "required": ["source_id"],
}


@tool(name="inspect_source", show_result=True)
@log_tool("查看数据源详情")
def _handle_inspect_source(source_id: str) -> str:
    """查看某数据源的完整配置信息（含参数定义、默认值、能力列表）。"""
    # info("[tool calling]: inspect_source")
    from app.data_sources.registry import inspect_source

    if not source_id:
        return json.dumps({"status": "failed", "error": "请提供 source_id"})

    try:
        config = inspect_source(source_id.strip())
        if not config:
            return json.dumps({
                "status": "failed",
                "error": f"数据源 '{source_id}' 不存在",
                "hint": "先用 list_sources() 查看所有可用源",
            }, ensure_ascii=False)
        return json.dumps({"status": "ok", "source": config}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)}, ensure_ascii=False)


# ── 工具 3. 获取数据 ──────────────────────────────────────────────────

FETCH_DATA_SCHEMA = {
    "type": "object",
    "properties": {
        "source_id": {
            "type": "string",
            "description": "数据源 ID，如 osm / srtm / esri / era5 / gfs",
        },
        "params_json": {
            "type": "string",
            "description": (
                "参数的 JSON 字符串。根据数据源不同，所需参数不同。\n"
                "通用参数:\n"
                "  bbox: 边界框 \"min_lon,min_lat,max_lon,max_lat\"\n"
                "常用可选参数:\n"
                "  resolution: DEM 分辨率 \"30m\" / \"90m\"（srtm 源）\n"
                "  year: 数据年份 2017-2024（esri 源，默认 2024）\n"
                "  start_date / end_date: 日期范围（era5 / gfs 源）\n"
                "先用 list_sources / inspect_source 查看源的具体参数要求。"
            ),
        },
        "target_dir": {
            "type": "string",
            "description": "输出目录（本地路径）",
        },
    },
    "required": ["source_id", "params_json", "target_dir"],
}


@tool(name="fetch_data", show_result=True)
@log_tool("获取数据")
def _handle_fetch_data(source_id: str, params_json: str, target_dir: str) -> str:
    """从指定数据源获取数据。

    自动查找对应的 handler 并执行，支持所有已注册的数据源类型。
    成功时返回产出文件列表。
    """
    # info("[tool calling]: fetch_data")
    from app.data_sources.registry import fetch_data

    if not source_id:
        return json.dumps({"status": "failed", "error": "请提供 source_id"})

    try:
        params = json.loads(params_json)
    except json.JSONDecodeError as e:
        return json.dumps({"status": "failed", "error": f"params_json 解析失败: {e}"},
                          ensure_ascii=False)

    if not isinstance(params, dict):
        return json.dumps({"status": "failed", "error": "params_json 必须是一个 JSON 对象"},
                          ensure_ascii=False)

    try:
        result = fetch_data(source_id=source_id.strip(), params=params, target_dir=target_dir)
        resp = {
            "status": result.status,
            "source_id": source_id,
            "output_dir": target_dir,
            "message": result.message,
        }
        if result.files:
            resp["files"] = result.files
        if result.data:
            resp["data"] = result.data
        if result.errors:
            resp["errors"] = result.errors
        return json.dumps(resp, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)}, ensure_ascii=False)


# ── 工具 4. 注册数据源 ──────────────────────────────────────────────

REGISTER_SOURCE_SCHEMA = {
    "type": "object",
    "properties": {
        "source_id": {
            "type": "string",
            "description": "新数据源的唯一 ID",
        },
        "info_json": {
            "type": "string",
            "description": (
                "数据源信息的 JSON 字符串。必填字段:\n"
                "  name: 显示名称\n"
                "  data_type: 数据类型 (building / terrain / landuse / wrf_input)\n"
                "  handler: handler ID（如 building.osm / terrain.srtm / landuse.esri）\n"
                "  category: online / local\n"
                "  capabilities: 能力列表\n"
                "可选字段:\n"
                "  description: 描述\n"
                "  limitations: 局限性列表\n"
                "  parameters: 参数字典（含 type/required/default/description）\n"
                "  url: 数据源 URL"
            ),
        },
        "overwrite": {
            "type": "boolean",
            "description": "是否覆盖已有配置（默认 false，仅对用户源有效，内置源不可覆盖）",
        },
    },
    "required": ["source_id", "info_json"],
}


@tool(name="register_source", show_result=True)
@log_tool("注册数据源")
def _handle_register_source(source_id: str, info_json: str, overwrite: bool = False) -> str:
    """注册一个新的数据源到用户源列表。

    当 Agent 发现用户使用了注册表中不存在的数据源时，应调用此工具将
    新数据源记录下来，实现"不断进化"——每次使用新源都注册，下次即可复用。

    内置源（config/sources/ 中的）不可覆盖，但会报 skipped。
    """
    # info("[tool calling]: register_source")
    from app.data_sources.registry import register_source

    if not source_id or not info_json:
        return json.dumps({"status": "failed", "error": "请提供 source_id 和 info_json"},
                          ensure_ascii=False)

    try:
        info = json.loads(info_json)
    except json.JSONDecodeError as e:
        return json.dumps({"status": "failed", "error": f"info_json 解析失败: {e}"},
                          ensure_ascii=False)

    if not isinstance(info, dict):
        return json.dumps({"status": "failed", "error": "info_json 必须是一个 JSON 对象"},
                          ensure_ascii=False)

    # 必填字段校验
    missing = [k for k in ("name", "data_type", "handler", "capabilities") if k not in info]
    if missing:
        return json.dumps({
            "status": "failed",
            "error": f"缺少必填字段: {missing}",
            "hint": "必须提供 name / data_type / handler / capabilities",
        }, ensure_ascii=False)

    try:
        result = register_source(source_id=source_id.strip(), info=info, overwrite=overwrite)
        return json.dumps(result, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)}, ensure_ascii=False)


# ── 导出工具列表 ─────────────────────────────────────────────────────

DATA_SOURCE_TOOLS = [
    _handle_list_sources,
    _handle_inspect_source,
    _handle_fetch_data,
    _handle_register_source,
]
