"""工具定义 — 将现有 Python 模块包装成 AI 可调用的工具。

注册方式: 各工具函数使用 @tool 装饰器，导出工具列表供 Agent 注册。
"""

from agent.tools.group_registry import (
    collect_all_grouped_tools,
    collect_tools_for_groups,
    get_tool_group_mapping,
    get_tool_names_for_groups,
)
from agent.tools.remote_control.tools import REMOTE_CONTROL_TOOLS
from agent.tools.history.tools import HISTORY_TOOLS
from agent.tools.skill_control.tools import SKILL_CONTROL_TOOLS
from agent.tools.simulation_control.tools import SIMULATION_CONTROL_TOOLS

__all__ = [
    "HISTORY_TOOLS",
    "REMOTE_CONTROL_TOOLS",
    "SKILL_CONTROL_TOOLS",
    "SIMULATION_CONTROL_TOOLS",
    "collect_all_grouped_tools",
    "collect_tools_for_groups",
    "get_tool_group_mapping",
    "get_tool_names_for_groups",
]
