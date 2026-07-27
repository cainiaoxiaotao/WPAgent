"""Runtime-managed simulation optimization workspace tests."""

from __future__ import annotations

import json
from pathlib import Path

from agent.provider.base import ToolCall
from agent.output import init_output
from agent.runtime import WPAgent
from agent.runtime_core.capability_loading import ActiveCapabilityState
from agent.runtime_core.lifecycle_context import RuntimeLifecycleState
from agent.runtime_core.optimization_closure import (
    assess_optimization_closure,
    optimization_publication_error,
)
from agent.tools.execution.tools import _handle_execute_python
from agent.tools.file_control.tools import _handle_read_file
from app.common.state import StateManager


def _agent(tmp_path: Path, monkeypatch) -> WPAgent:
    """Create a minimal Runtime scoped to one optimization AgentRun."""
    monkeypatch.setattr(StateManager, "_projects_root", tmp_path / "projects")
    init_output(str(tmp_path / "logs"))
    agent = WPAgent(
        api_key="test-key",
        provider="openai",
        model="test-model",
        base_url="https://example.invalid/v1",
        system_prompt="test prompt",
        tools=[_handle_execute_python],
    )
    agent._capability_state = ActiveCapabilityState(
        stage_skill_names=["simulation-optimization"],
    )
    agent._lifecycle_state = RuntimeLifecycleState(
        project_id="project-1",
        conversation_id="conversation-1",
        simulation_case_id="simulation-1",
        workflow_step_id="step-1",
    )
    agent._active_agent_run_id = "arun-1"
    return agent


def test_runtime_creates_agent_run_optimization_workdir(
    tmp_path: Path,
    monkeypatch,
):
    """Runtime owns the optimization path and includes the AgentRun ID."""
    agent = _agent(tmp_path, monkeypatch)

    workdir = agent._optimization_workdir()

    assert workdir is not None
    resolved = (Path(__file__).parents[1] / workdir).resolve()
    assert resolved == (
        tmp_path
        / "projects"
        / "project-1"
        / "conversations"
        / "conversation-1"
            / "simulation_cases"
            / "simulation-1"
            / "work"
            / "arun-1"
            / "opt"
        ).resolve()
    assert resolved.is_dir()


def test_runtime_injects_workdir_and_rejects_another_work_id(
    tmp_path: Path,
    monkeypatch,
):
    """Optimization Python cannot explicitly target an invented work ID."""
    agent = _agent(tmp_path, monkeypatch)
    function = agent._all_tools["execute_python"]
    call = ToolCall(
        id="call-1",
        name="execute_python",
        input={
            "code": (
                "Path('data/projects/p/conversations/c/simulation_cases/s/"
                "work/opt_20260724_v2/optimization').mkdir(parents=True)"
            )
        },
    )

    agent._inject_lifecycle_tool_args(call, function)

    assert call.input["optimization_workdir"] == agent._optimization_workdir()
    error = agent._validate_managed_tool_call(call)
    assert error is not None
    assert "work/opt_20260724_v2" in error

    valid_call = ToolCall(
        id="call-2",
        name="execute_python",
        input={"code": "(optimization_workdir / 'comparisons').mkdir()"},
    )
    agent._inject_lifecycle_tool_args(valid_call, function)
    assert agent._validate_managed_tool_call(valid_call) is None


def test_stable_optimization_script_body_is_not_returned():
    """Stable executable scripts must not consume LLM context."""
    result = json.loads(
        _handle_read_file.entrypoint(
            path=(
                "skills/simulation-optimization/scripts/"
                "candidate_comparison.py"
            )
        )
    )

    assert result["status"] == "skipped"
    assert result["allowed_actions"] == ["copy", "execute"]


def test_optimization_closure_requires_valid_gates_and_published_artifact(
    tmp_path: Path,
):
    """Optimization completion follows gates, publication, and user decision."""
    bundle = tmp_path / "comparisons" / "run-candidate"
    bundle.mkdir(parents=True)
    report_path = bundle / "bundle_validation.json"

    report_path.write_text(
        json.dumps({"valid": False, "completion_allowed": False}),
        encoding="utf-8",
    )
    invalid = assess_optimization_closure(tmp_path, "succeeded")
    assert invalid["lifecycle_status"] == "blocked"
    assert "门禁未通过" in invalid["status_reason"]
    assert optimization_publication_error(tmp_path) is not None

    report_path.write_text(
        json.dumps({"valid": True, "completion_allowed": False}),
        encoding="utf-8",
    )
    waiting = assess_optimization_closure(tmp_path, "succeeded")
    assert waiting["lifecycle_status"] == "blocked"
    assert "等待用户" in waiting["status_reason"]
    assert optimization_publication_error(tmp_path) is None

    report_path.write_text(
        json.dumps({"valid": True, "completion_allowed": True}),
        encoding="utf-8",
    )
    unpublished = assess_optimization_closure(tmp_path, "failed")
    assert unpublished["lifecycle_status"] == "blocked"
    assert "Artifact 发布失败" in unpublished["status_reason"]

    completed = assess_optimization_closure(tmp_path, "succeeded")
    assert completed["lifecycle_status"] == "completed"
