"""Runtime preparation helpers.

This module prepares the prompt and tool set for one user-triggered agent run.
It keeps intent routing and tool selection outside the main runtime loop.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agno.tools.function import Function


BASELINE_TOOL_NAMES = {
    "inspect_path",
    "list_files",
    "read_file",
    "search_files",
    "search_text",
    "ssh_execute",
    "remote_connection_status",
    "check_remote_env",
    "web_search",
    "fetch_webpage",
    "browser_read_page",
    "load_skill",
}
"""Tools exposed in every run, independent of the routed skill."""


@dataclass
class RuntimePreparation:
    """Prepared prompt, tools, and routing metadata for one agent run."""

    intent_data: dict[str, Any]
    active_tools: dict[str, Function]
    tool_schemas: list[dict[str, Any]]
    tool_group_names: list[str]
    loaded_skill_names: list[str]
    system_prompt: str
    baseline_tool_names: list[str]


# 合并基础工具和当前 skill 选择出的工具。
def build_active_tools(
    all_tools: dict[str, Function],
    selected_tools: list[Function],
) -> dict[str, Function]:
    """Return the actual tools visible and executable in this runtime run."""
    active: dict[str, Function] = {}

    for name in sorted(BASELINE_TOOL_NAMES):
        fn = all_tools.get(name)
        if fn is not None:
            active[name] = fn

    for tool in selected_tools:
        if tool.name in all_tools and tool.name not in active:
            active[tool.name] = tool

    return active


# 将 Function 对象转换为 OpenAI function calling schema。
def build_tool_schemas(active_tools: dict[str, Function]) -> list[dict[str, Any]]:
    """Return provider tool schemas generated from active Function objects."""
    return [
        {"type": "function", "function": fn.to_dict()}
        for fn in active_tools.values()
    ]


# 找出本轮实际暴露成功的基础工具名。
def get_loaded_baseline_tool_names(active_tools: dict[str, Function]) -> list[str]:
    """Return baseline tool names that are available in active tools."""
    return sorted(name for name in BASELINE_TOOL_NAMES if name in active_tools)


# 根据用户输入完成意图分类、skill 加载和工具选择。
def prepare_runtime_for_input(
    *,
    provider: Any,
    user_input_str: str,
    base_system_prompt: str,
    all_tools: dict[str, Function],
    routing_context: str = "",
) -> RuntimePreparation:
    """Prepare system prompt and active tools for the current user input."""
    from app.capabilities.task_routing.classifier import (
        classify_intent,
        prepare_runtime as prepare_capability_runtime,
    )
    from app.skills import SkillLoader

    # print(f"[ROUTING] 用户输入: {user_input_str!r}")
    intent_data = classify_intent(
        provider,
        user_input_str,
        routing_context=routing_context,
    )
    # print(f"[LLM_CLASSIFY] intent={intent_data['intent']} skills={intent_data.get('skills_to_load', [])}")

    result = prepare_capability_runtime(intent_data, SkillLoader(), base_system_prompt)
    active_tools = build_active_tools(all_tools, result["tool_functions"])
    tool_schemas = build_tool_schemas(active_tools)

    return RuntimePreparation(
        intent_data=intent_data,
        active_tools=active_tools,
        tool_schemas=tool_schemas,
        tool_group_names=result["tool_group_names"],
        loaded_skill_names=[doc.name for doc in result["skills"]],
        system_prompt=result["system_prompt"],
        baseline_tool_names=get_loaded_baseline_tool_names(active_tools),
    )
