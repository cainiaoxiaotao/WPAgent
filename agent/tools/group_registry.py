"""Runtime tool group 映射注册表。

V4 runtime 通过 Router 输出的 tool_groups_to_enable 选择本轮可见工具。
这里按能力域组织工具，避免每轮把全部工具一次性暴露给 LLM。
"""

from __future__ import annotations

from agno.tools.function import Function
from agno.tools import Toolkit as _Toolkit


class UnknownToolGroupError(ValueError):
    """Raised when a Skill references a tool group that is not registered."""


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
    """加载所有工具源，并映射到 Runtime 使用的 tool group。"""
    from agent.tools.wrf.tools import WRF_TOOLS
    from agent.tools.palm.tools import PALM_TOOLS
    from agent.tools.knowledge.tools import KNOWLEDGE_TOOLS
    from agent.tools.data.tools import DATA_TOOLS
    from agent.tools.file_control.tools import FILE_CONTROL_TOOLS
    from agent.tools.validation.tools import VALIDATION_TOOLS
    from agent.tools.execution.tools import EXECUTION_TOOLS
    from agent.tools.data.source_tools import DATA_SOURCE_TOOLS
    from agent.tools.radar.tools import RADAR_TOOLS
    from agent.tools.obsgrid.tools import OBSGRID_TOOLS
    from agent.tools.download.tools import DOWNLOAD_TOOLS
    from agent.tools.qloop.tools import QLOOP_TOOLS
    from agent.tools.evolution.tools import EVOLUTION_TOOLS
    from agent.tools.experience_control.tools import EXPERIENCE_CONTROL_TOOLS
    from agent.tools.web.tools import WEB_TOOLS
    from agent.tools.remote_control.tools import REMOTE_CONTROL_TOOLS
    from agent.tools.history.tools import HISTORY_TOOLS
    from agent.tools.skill_control.tools import SKILL_CONTROL_TOOLS
    from agent.tools.simulation_control.tools import SIMULATION_CONTROL_TOOLS
    from agent.tools.report_control.tools import REPORT_CONTROL_TOOLS

    file_read_tools = _select_by_name(FILE_CONTROL_TOOLS, {"read_file"})
    # 环境预检是 WRF 配置生成的必要输入，必须随 wrf 工具组暴露。
    wrf_domain_tools = _flatten(WRF_TOOLS)

    return {
        "file_control": _flatten(FILE_CONTROL_TOOLS),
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
        "wrf": _flatten(wrf_domain_tools + VALIDATION_TOOLS + QLOOP_TOOLS),
        "palm": _flatten(PALM_TOOLS + VALIDATION_TOOLS + QLOOP_TOOLS),
        "remote": _flatten(REMOTE_CONTROL_TOOLS),
        "web": _flatten(WEB_TOOLS),
        "execution": _flatten(EXECUTION_TOOLS),
        "plot": _flatten(
            EXECUTION_TOOLS
            + file_read_tools
            + _select_by_name(WRF_TOOLS, {"generate_plots", "extract_metrics"})
            + REPORT_CONTROL_TOOLS
        ),
        "evolution": _flatten(EVOLUTION_TOOLS + EXPERIENCE_CONTROL_TOOLS),
        "execution_history": _flatten(HISTORY_TOOLS),
        "skill_control": _flatten(SKILL_CONTROL_TOOLS),
        "simulation_control": _flatten(SIMULATION_CONTROL_TOOLS),
    }


def get_tool_group_mapping() -> dict[str, list[Function]]:
    """返回 group → tools 映射。"""
    return _load_group_sources()


def validate_tool_group_names(
    group_names: list[str],
    mapping: dict[str, list[Function]] | None = None,
) -> None:
    """校验所有 tool group 已注册，禁止静默忽略拼写或配置错误。"""
    available = mapping or get_tool_group_mapping()
    unknown = sorted(set(group_names) - set(available))
    if unknown:
        raise UnknownToolGroupError(
            f"未注册的 tool group: {', '.join(unknown)}"
        )


def collect_tools_for_groups(group_names: list[str]) -> list[Function]:
    """按 tool group 名称收集工具，并拒绝未知 group。"""
    mapping = get_tool_group_mapping()
    validate_tool_group_names(group_names, mapping)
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
