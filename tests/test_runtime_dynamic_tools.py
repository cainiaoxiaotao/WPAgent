"""Runtime 基础工具与动态 Skill 工具暴露测试。"""

from __future__ import annotations

from agent.runtime_core.capability_loading import (
    ActiveCapabilityState,
    build_capability_transition,
)
from agent.runtime_core.preparation import BASELINE_TOOL_NAMES, build_active_tools
from agent.tools import collect_all_grouped_tools, get_tool_names_for_groups


# 将完整工具仓库转换成按名称索引的字典。
def _all_tools_by_name():
    return {tool.name: tool for tool in collect_all_grouped_tools()}


# 验证基础工具集只提供通用能力，不会提前暴露全部模拟工具。
def test_baseline_tools_are_small_and_general():
    all_tools = _all_tools_by_name()
    active = build_active_tools(all_tools, [])

    assert set(active) == BASELINE_TOOL_NAMES.intersection(all_tools)
    assert "read_file" in active
    assert "load_skill" in active
    assert "run_wrf" not in active
    assert "run_palm" not in active
    assert len(active) < len(all_tools)


# 验证 WRF 工具组不会混入 PALM 执行工具。
def test_wrf_group_does_not_expose_palm_execution():
    wrf_names = set(get_tool_names_for_groups(["wrf", "remote", "execution"]))
    all_names = set(_all_tools_by_name())

    assert "run_wrf" in wrf_names
    assert "check_wrf_job" in wrf_names
    assert "collect_wrf_outputs" in wrf_names
    assert "run_palm" not in wrf_names
    assert len(wrf_names) < len(all_names)


# 验证加载 wrf-execution 后会同时获得生命周期工具和 WRF 执行工具。
def test_wrf_skill_transition_adds_only_required_capabilities():
    all_tools = _all_tools_by_name()
    current = build_active_tools(all_tools, [])
    transition = build_capability_transition(
        skill_names_json='["wrf-execution"]',
        mode="stage",
        reason="开始执行 WRF",
        current_state=ActiveCapabilityState(
            stage_skill_names=["simulation-planning"],
        ),
        current_tools=current,
        all_tools=all_tools,
    )

    assert transition.state.stage_skill_names == [
        "lifecycle-management",
        "wrf-execution",
    ]
    assert "update_workflow_step_status" in transition.active_tools
    assert "run_wrf" in transition.active_tools
    assert "run_palm" not in transition.active_tools
    assert set(transition.tool_schemas[index]["function"]["name"] for index in range(len(transition.tool_schemas))) == set(transition.active_tools)


# 验证配置生成 Skill 会获得 Python 计算能力，但不会恢复旧生成工具。
def test_wrf_namelist_generation_exposes_python_domain_calculation():
    all_tools = _all_tools_by_name()
    current = build_active_tools(all_tools, [])
    transition = build_capability_transition(
        skill_names_json='["wrf-namelist-generation"]',
        mode="stage",
        reason="计算并生成 WRF domain",
        current_state=ActiveCapabilityState(
            stage_skill_names=["simulation-planning"],
        ),
        current_tools=current,
        all_tools=all_tools,
    )

    assert "execute_python" in transition.active_tools
    assert "save_namelist_config" in transition.active_tools
    assert "generate_namelist" not in transition.active_tools
