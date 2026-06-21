"""工具定义 — 将现有 Python 模块包装成 AI 可调用的工具。

注册方式: 各工具函数使用 @tool 装饰器，导出工具列表供 Agent 注册。
"""

from agent.tools.group_registry import (
    collect_all_grouped_tools,
    collect_tools_for_groups,
    get_tool_group_mapping,
    get_tool_names_for_groups,
)
from agent.tools.control_tools import (
    ARTIFACT_CONTROL_TOOLS,
    CASE_CONTROL_TOOLS,
    CONTROL_TOOLS,
    SIMULATION_STATUS_TOOLS,
)
from agent.tools.plan_control_tools import PLAN_CONTROL_TOOLS
from agent.tools.job_control_tools import JOB_CONTROL_TOOLS
from agent.tools.remote_control_tools import REMOTE_CONTROL_TOOLS
from agent.tools.wrf_control_tools import WRF_CONTROL_TOOLS
from agent.tools.palm_control_tools import PALM_CONTROL_TOOLS
from agent.tools.report_control_tools import REPORT_CONTROL_TOOLS
from agent.tools.experience_control_tools import EXPERIENCE_CONTROL_TOOLS

__all__ = [
    "ARTIFACT_CONTROL_TOOLS",
    "CASE_CONTROL_TOOLS",
    "CONTROL_TOOLS",
    "EXPERIENCE_CONTROL_TOOLS",
    "JOB_CONTROL_TOOLS",
    "PALM_CONTROL_TOOLS",
    "PLAN_CONTROL_TOOLS",
    "REPORT_CONTROL_TOOLS",
    "REMOTE_CONTROL_TOOLS",
    "SIMULATION_STATUS_TOOLS",
    "WRF_CONTROL_TOOLS",
    "collect_all_grouped_tools",
    "collect_tools_for_groups",
    "get_tool_group_mapping",
    "get_tool_names_for_groups",
]
