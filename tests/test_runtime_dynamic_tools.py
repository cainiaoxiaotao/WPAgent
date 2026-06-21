"""WpaAgent 动态工具暴露测试。"""

from __future__ import annotations

from pathlib import Path

from agent.output import init_output
from agent.runtime import WpaAgent
from agent.tools import collect_all_grouped_tools, get_tool_names_for_groups
from app.common.state import StateManager
from app.common.project import ProjectManager
from app.common.case import CaseManager
from app.common.plan import PlanManager
from app.common.models import Plan, StageState


def _make_agent(tmp_path: Path) -> WpaAgent:
    init_output(str(tmp_path / "logs"))
    return WpaAgent(
        api_key="test-key",
        model="test-model",
        base_url="https://example.invalid/v1",
        system_prompt="BASE PROMPT",
        tools=collect_all_grouped_tools(),
        memory_dir="",
    )


def test_tool_group_registry_does_not_expose_everything_for_wrf():
    wrf_names = set(get_tool_names_for_groups([
        "case", "artifact", "wrf", "data", "plan", "job", "remote", "knowledge",
    ]))
    all_names = {tool.name for tool in collect_all_grouped_tools()}

    assert "create_case" in wrf_names
    assert "create_plan" in wrf_names
    assert "register_artifact" in wrf_names
    assert "create_job" in wrf_names
    assert "ssh_execute" in wrf_names
    assert "check_wrf_job" in wrf_names
    assert "collect_wrf_outputs" in wrf_names
    assert "validate_wrf_output" in wrf_names
    assert "decompose_task" not in wrf_names
    assert "generate_namelist" in wrf_names
    assert "run_wrf" in wrf_names
    assert "download_trial" not in wrf_names
    assert "validate_wrf" not in wrf_names
    assert "query_knowledge" in wrf_names
    assert "run_palm" not in wrf_names
    assert len(wrf_names) < len(all_names)


def test_prepare_runtime_general_chat_has_no_tools(tmp_path: Path):
    agent = _make_agent(tmp_path)

    agent._prepare_runtime("你好")

    assert agent._last_preparation.intent == "general_chat"
    assert agent._tools == {}
    assert agent._tool_schemas == []
    assert agent._provider.config.system_prompt == "BASE PROMPT"


def test_prepare_runtime_wrf_selects_wrf_tools_and_skill_context(tmp_path: Path):
    agent = _make_agent(tmp_path)

    agent._prepare_runtime("我想运行WRF模拟")

    assert agent._last_preparation.intent == "wrf_simulation"
    assert "create_case" in agent._tools
    assert "create_plan" in agent._tools
    assert "register_artifact" in agent._tools
    assert "create_job" in agent._tools
    assert "ssh_execute" in agent._tools
    assert "check_wrf_job" in agent._tools
    assert "collect_wrf_outputs" in agent._tools
    assert "validate_wrf_output" in agent._tools
    assert "decompose_task" not in agent._tools
    assert "generate_namelist" in agent._tools
    assert "run_wrf" in agent._tools
    assert "download_trial" not in agent._tools
    assert "validate_wrf" not in agent._tools
    assert "run_palm" not in agent._tools
    assert "## Skill: simulation-planning" in agent._provider.config.system_prompt
    assert "## Skill: wrf-namelist-generation" in agent._provider.config.system_prompt


def test_prepare_runtime_wrf_to_palm_keeps_backend_out_of_top_prompt(tmp_path: Path):
    agent = _make_agent(tmp_path)

    agent._prepare_runtime("用WRF驱动PALM做嵌套模拟")

    assert agent._last_preparation.intent == "wrf_to_palm_simulation"
    assert "wrf" in agent._active_tool_group_names
    assert "palm" in agent._active_tool_group_names
    assert "run_wrf" in agent._tools
    assert "run_palm" in agent._tools
    assert "## Skill: palm-driver-generation" in agent._provider.config.system_prompt
    assert "## Skill: palmpy-workflow" not in agent._provider.config.system_prompt
    assert agent._last_preparation.backend_skill_names_by_parent() == {
        "palm-driver-generation": ["palmpy-workflow", "wrf4palm-workflow"]
    }


def test_set_mode_preserves_active_skill_context(tmp_path: Path):
    agent = _make_agent(tmp_path)
    agent._prepare_runtime("我想运行WRF模拟")

    agent.set_mode("qa")
    assert "## Skill: simulation-planning" in agent._provider.config.system_prompt
    assert "当前模式：问答" in agent._provider.config.system_prompt

    agent.set_mode("normal")
    assert "## Skill: simulation-planning" in agent._provider.config.system_prompt
    assert "当前模式：问答" not in agent._provider.config.system_prompt


def test_runtime_plan_gate_accepts_new_active_plan(tmp_path: Path):
    StateManager._projects_root = tmp_path / "projects"
    StateManager._projects_root.mkdir()
    try:
        ProjectManager.create_project("proj")
        CaseManager.create_case("proj", "case_001")
        PlanManager.create_plan("proj", "case_001", Plan(
            plan_id="plan_001",
            case_id="case_001",
            project_id="proj",
            stages=[StageState(stage="wrf-execution", skill="wrf-execution")],
        ))

        agent = _make_agent(tmp_path)
        agent._active_project_id = "proj"
        agent._active_case_id = "case_001"

        assert agent._has_active_execution_plan({}) is True
    finally:
        StateManager._projects_root = None
