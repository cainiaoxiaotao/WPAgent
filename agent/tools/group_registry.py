"""旧工具到新 tool group 的映射注册表。

V4 runtime 通过 Router 输出的 tool_groups_to_enable 选择本轮可见工具。
这里仍复用旧工具实现，但不再每轮全部暴露给 LLM。
"""

from __future__ import annotations

from agno.tools.function import Function
from agno.tools import Toolkit as _Toolkit


def _flatten(tools: list) -> list[Function]:
    """展开 Function / Toolkit 列表。"""
    flattened: list[Function] = []
    for tool in tools:
        if isinstance(tool, Function):
            flattened.append(tool)
        elif isinstance(tool, _Toolkit):
            flattened.extend(tool.get_functions())
    return flattened


def _select_by_name(tools: list, names: set[str]) -> list[Function]:
    """从工具列表中按名称筛选。"""
    return [tool for tool in _flatten(tools) if tool.name in names]


def _exclude_by_name(tools: list, names: set[str]) -> list[Function]:
    """从工具列表中排除指定名称。"""
    return [tool for tool in _flatten(tools) if tool.name not in names]


def _dedupe(tools: list[Function]) -> list[Function]:
    """按工具名称去重，保留首次出现顺序。"""
    seen: set[str] = set()
    result: list[Function] = []
    for tool in tools:
        if tool.name in seen:
            continue
        seen.add(tool.name)
        result.append(tool)
    return result


def _load_group_sources() -> dict[str, list[Function]]:
    """加载所有旧工具源，并映射到新 tool group。"""
    from agent.tools.wrf_tools import WRF_TOOLS
    from agent.tools.palm_tools import PALM_TOOLS
    from agent.tools.knowledge_tools import KNOWLEDGE_TOOLS
    from agent.tools.data_tools import DATA_TOOLS
    from agent.tools.debug_tools import DEBUG_TOOLS
    from agent.tools.validation_tools import VALIDATION_TOOLS
    from agent.tools.execution_tools import EXECUTION_TOOLS
    from agent.tools.data_source_tools import DATA_SOURCE_TOOLS
    from agent.tools.radar_tools import RADAR_TOOLS
    from agent.tools.obsgrid_tools import OBSGRID_TOOLS
    from agent.tools.download_tools import DOWNLOAD_TOOLS
    from agent.tools.qloop_tools import QLOOP_TOOLS
    from agent.tools.evolution_tools import EVOLUTION_TOOLS
    from agent.tools.web_tools import WEB_TOOLS
    from agent.tools.control_tools import (
        CASE_CONTROL_TOOLS,
        ARTIFACT_CONTROL_TOOLS,
        SIMULATION_STATUS_TOOLS,
    )
    from agent.tools.plan_control_tools import PLAN_CONTROL_TOOLS
    from agent.tools.job_control_tools import JOB_CONTROL_TOOLS
    from agent.tools.remote_control_tools import REMOTE_CONTROL_TOOLS
    from agent.tools.wrf_control_tools import WRF_CONTROL_TOOLS
    from agent.tools.palm_control_tools import PALM_CONTROL_TOOLS
    from agent.tools.report_control_tools import REPORT_CONTROL_TOOLS
    from agent.tools.experience_control_tools import EXPERIENCE_CONTROL_TOOLS

    debug_read_tools = _select_by_name(DEBUG_TOOLS, {"read_file"})

    return {
        "case": _flatten(CASE_CONTROL_TOOLS),
        "artifact": _flatten(ARTIFACT_CONTROL_TOOLS),
        "simulation_status": _flatten(SIMULATION_STATUS_TOOLS),
        "plan": _flatten(PLAN_CONTROL_TOOLS),
        "knowledge": _flatten(KNOWLEDGE_TOOLS),
        "data": _flatten(
            DATA_TOOLS
            + DATA_SOURCE_TOOLS
            + DOWNLOAD_TOOLS
            + RADAR_TOOLS
            + OBSGRID_TOOLS
            + _select_by_name(
                PALM_TOOLS,
                {
                    "download_dem_srtm",
                    "download_landuse_esri",
                    "download_building_osm",
                    "clip_raster",
                    "reproject_vector",
                    "upload_palm_data",
                },
            )
        ),
        "wrf": _flatten(
            WRF_CONTROL_TOOLS
            + _exclude_by_name(
                WRF_TOOLS,
                {
                    "run_wrf",
                    "generate_namelist",
                    "validate_namelist_config",
                    "download_trial",
                    "validate_wrf",
                    "list_trials",
                    "cleanup_trials",
                    "check_remote_env",
                    "check_wrf_job",
                },
            )
            + VALIDATION_TOOLS
            + QLOOP_TOOLS
        ),
        "palm": _flatten(
            PALM_CONTROL_TOOLS
            + _exclude_by_name(
                PALM_TOOLS,
                {
                    "generate_palmpy_config",
                    "run_palmpy",
                    "generate_wrf4palm_config",
                    "run_wrf4palm",
                    "generate_palm_namelist",
                    "run_palm",
                    "check_palm_env",
                    "check_palm_job",
                    "download_palm_trial",
                    "inspect_palm_output",
                    "validate_palm_output",
                    "validate_palm_era5",
                    "list_wrf_trials",
                    "prepare_wrf4palm_data",
                    "diagnose_palm_log",
                },
            )
            + VALIDATION_TOOLS
            + QLOOP_TOOLS
        ),
        "job": _flatten(JOB_CONTROL_TOOLS),
        "remote": _flatten(REMOTE_CONTROL_TOOLS),
        "web": _flatten(WEB_TOOLS),
        "plot": _flatten(
            REPORT_CONTROL_TOOLS
            +
            EXECUTION_TOOLS
            + debug_read_tools
            + _select_by_name(WRF_TOOLS, {"generate_plots", "extract_metrics"})
        ),
        "evolution": _flatten(EXPERIENCE_CONTROL_TOOLS + EVOLUTION_TOOLS),
    }


def get_tool_group_mapping() -> dict[str, list[Function]]:
    """返回 group → tools 映射。"""
    return _load_group_sources()


def collect_tools_for_groups(group_names: list[str]) -> list[Function]:
    """按 tool group 名称收集工具。未知 group 忽略，由 RuntimePreparation 先校验。"""
    mapping = get_tool_group_mapping()
    selected: list[Function] = []
    for group_name in group_names:
        selected.extend(mapping.get(group_name, []))
    return _dedupe(selected)


def collect_all_grouped_tools() -> list[Function]:
    """收集所有受 tool group 管理的工具。"""
    selected: list[Function] = []
    for tools in get_tool_group_mapping().values():
        selected.extend(tools)
    return _dedupe(selected)


def get_tool_names_for_groups(group_names: list[str]) -> list[str]:
    """返回一组 tool group 对应的工具名。"""
    return [tool.name for tool in collect_tools_for_groups(group_names)]
