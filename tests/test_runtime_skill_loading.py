"""Tests for runtime Skill and tool-set transitions."""

from __future__ import annotations

import json

import pytest
from agno.tools import tool

from agent.output import init_output
from agent.provider.base import ToolCall
from agent.runtime import WPAgent
from agent.runtime_core.capability_loading import (
    ActiveCapabilityState,
    build_capability_transition,
)
from agent.tools import collect_all_grouped_tools
from agent.tools.skill_control.tools import _handle_load_skill
from app.skills.loader import SkillLoader


def _all_tools_by_name():
    """Return the real tool repository indexed by function name."""
    return {tool_fn.name: tool_fn for tool_fn in collect_all_grouped_tools()}


def test_stage_transition_replaces_stage_and_loads_wrf_tools():
    """stage mode replaces the main Skill and exposes its complete tool groups."""
    all_tools = _all_tools_by_name()
    transition = build_capability_transition(
        skill_names_json='["wrf-execution"]',
        mode="stage",
        reason="start WRF",
        current_state=ActiveCapabilityState(
            stage_skill_names=["simulation-planning"],
        ),
        current_tools={"load_skill": all_tools["load_skill"]},
        all_tools=all_tools,
    )

    assert transition.state.stage_skill_names == [
        "lifecycle-management",
        "wrf-execution",
    ]
    assert transition.state.appended_skill_names == []
    assert transition.tool_group_names == [
        "simulation_control",
        "wrf",
        "remote",
        "execution",
    ]
    assert "run_wrf" in transition.active_tools
    assert transition.requested_documents[0].content
    assert transition.result_payload()["loaded_skills"][0]["content"]


def test_append_transition_preserves_stage_and_previous_auxiliary_skills():
    """append mode keeps the main stage and adds auxiliary capabilities."""
    all_tools = _all_tools_by_name()
    transition = build_capability_transition(
        skill_names_json='["data-preparation"]',
        mode="append",
        reason="prepare observations",
        current_state=ActiveCapabilityState(
            stage_skill_names=["lifecycle-management", "wrf-execution"],
            appended_skill_names=["wrf-job-monitoring"],
        ),
        current_tools={"load_skill": all_tools["load_skill"]},
        all_tools=all_tools,
    )

    assert transition.state.stage_skill_names == [
        "lifecycle-management",
        "wrf-execution",
    ]
    assert transition.state.appended_skill_names == [
        "wrf-job-monitoring",
        "data-preparation",
    ]
    assert "run_wrf" in transition.active_tools
    assert "check_data_source" in transition.active_tools


def test_simulation_optimization_loads_review_and_analysis_tools():
    """Optimization exposes analysis execution without WRF/PALM run tools."""
    all_tools = _all_tools_by_name()
    transition = build_capability_transition(
        skill_names_json='["simulation-optimization"]',
        mode="stage",
        reason="review validated simulation",
        current_state=ActiveCapabilityState(
            stage_skill_names=["wrf-output-validation"],
        ),
        current_tools={"load_skill": all_tools["load_skill"]},
        all_tools=all_tools,
    )

    assert transition.state.stage_skill_names == [
        "lifecycle-management",
        "simulation-optimization",
    ]
    assert transition.tool_group_names == [
        "simulation_control",
        "plot",
        "execution",
        "knowledge",
        "web",
    ]
    assert "execute_python" in transition.active_tools
    assert "generate_simulation_report" in transition.active_tools
    assert "update_workflow_step_status" in transition.active_tools
    assert "run_wrf" not in transition.active_tools
    assert "run_palm" not in transition.active_tools


def test_invalid_tool_group_fails_without_mutating_current_state(tmp_path):
    """An unknown tool group rejects the transition before Runtime state changes."""
    skill_dir = tmp_path / "broken-skill"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: broken-skill\n"
        "tool_groups:\n"
        "  - missing-group\n"
        "---\n\n"
        "Broken skill body.\n",
        encoding="utf-8",
    )
    current_state = ActiveCapabilityState(
        stage_skill_names=["simulation-planning"],
    )

    with pytest.raises(ValueError, match="未注册的 tool group"):
        build_capability_transition(
            skill_names_json='["broken-skill"]',
            mode="stage",
            reason="test failure",
            current_state=current_state,
            current_tools={},
            all_tools=_all_tools_by_name(),
            skill_loader=SkillLoader(skills_root=tmp_path),
        )

    assert current_state.stage_skill_names == ["simulation-planning"]


def test_load_skill_tool_always_returns_full_content():
    """Direct load_skill calls include complete SKILL.md content by default."""
    payload = json.loads(_handle_load_skill.entrypoint(
        skill_names_json='["wrf-execution"]',
        mode="stage",
        reason="test",
    ))

    assert payload["status"] == "ok"
    assert [item["name"] for item in payload["loaded_skills"]] == [
        "lifecycle-management",
        "wrf-execution",
    ]
    assert payload["loaded_skills"][1]["content"]
    assert "执行流程" in payload["loaded_skills"][1]["content"]


def test_runtime_applies_transition_after_current_tool_batch(tmp_path):
    """Tools following load_skill use the old snapshot before the switch applies."""
    calls: list[str] = []
    trace_payloads: list[dict] = []

    class _TraceRecorder:
        """Capture transition payloads without writing lifecycle files."""

        def record_skill_transition(self, payload: dict) -> None:
            trace_payloads.append(payload)

    @tool(name="batch_probe")
    def batch_probe() -> str:
        """Record that the old-batch tool still executed."""
        calls.append("batch_probe")
        return json.dumps({"status": "ok"})

    grouped_tools = collect_all_grouped_tools()
    init_output(str(tmp_path / "logs"))
    agent = WPAgent(
        api_key="test-key",
        provider="openai",
        model="test-model",
        base_url="https://example.invalid/v1",
        system_prompt="test prompt",
        tools=[*grouped_tools, batch_probe],
    )
    agent._capability_state = ActiveCapabilityState(
        stage_skill_names=["simulation-planning"],
    )
    agent._tools = {
        "load_skill": agent._all_tools["load_skill"],
        "batch_probe": agent._all_tools["batch_probe"],
    }
    agent._tool_schemas = []
    agent._last_preparation = {"loaded_skill_names": ["simulation-planning"]}
    agent._trace_recorder = _TraceRecorder()

    result = agent._handle_tool_calls([
        ToolCall(
            id="call_load",
            name="load_skill",
            input={
                "skill_names_json": '["wrf-execution"]',
                "mode": "stage",
                "reason": "start execution",
            },
        ),
        ToolCall(id="call_probe", name="batch_probe", input={}),
    ])

    assert result is None
    assert calls == ["batch_probe"]
    assert "batch_probe" not in agent._tools
    assert "run_wrf" in agent._tools
    assert agent._active_skill_names() == [
        "lifecycle-management",
        "wrf-execution",
    ]
    assert "## Skill: wrf-execution" in agent._provider.config.system_prompt
    assert "## Skill: simulation-planning" not in agent._provider.config.system_prompt
    assert {schema["function"]["name"] for schema in agent._tool_schemas} == set(
        agent._tools
    )
    load_message = next(
        message for message in agent._messages if message.tool_call_id == "call_load"
    )
    assert "执行流程" in str(load_message.content)
    assert trace_payloads[0]["active_skill_names"] == [
        "lifecycle-management",
        "wrf-execution",
    ]
    assert trace_payloads[0]["tool_count"] == len(agent._tools)
