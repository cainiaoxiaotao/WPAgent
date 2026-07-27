"""ExperienceDistiller 使用新生命周期 TraceEvent 的测试。"""

from __future__ import annotations

from agent.evolution.distiller import ExperienceDistiller
from agent.evolution.skill_registry import SkillRegistry
from agent.records.agent_run_records import (
    append_trace_event,
    complete_agent_run,
    start_agent_run,
)
from app.common.conversation import ConversationManager
from app.common.project import ProjectManager
from app.common.state import StateManager


# 创建 Project、Conversation、AgentRun 和 Trace，供 distiller 读取事件流。
def _prepare_trace(tmp_path, monkeypatch) -> tuple[str, str, str]:
    monkeypatch.setattr(StateManager, "_projects_root", tmp_path / "projects")
    project_id = "project_distill"
    conversation_id = "conversation_distill"
    ProjectManager.create_project(project_id, name="经验提炼测试")
    ConversationManager.create_conversation(
        project_id,
        conversation_id,
        title="经验提炼对话",
    )
    agent_run, _trace = start_agent_run(project_id, conversation_id)
    return project_id, conversation_id, agent_run.agent_run_id


# 验证 distiller 能从 tool_start/tool_end TraceEvent 中提炼候选经验。
def test_distiller_reads_lifecycle_trace_events(tmp_path, monkeypatch):
    project_id, conversation_id, agent_run_id = _prepare_trace(tmp_path, monkeypatch)

    append_trace_event(
        project_id,
        conversation_id,
        agent_run_id,
        "tool_start",
        "test",
        {
            "tool_call_id": "call_guard",
            "tool": "check_guard",
            "input": {},
        },
    )
    append_trace_event(
        project_id,
        conversation_id,
        agent_run_id,
        "tool_end",
        "test",
        {
            "tool_call_id": "call_guard",
            "tool": "check_guard",
            "status": "success",
            "output": {"status": "ok", "passed": True},
        },
    )
    append_trace_event(
        project_id,
        conversation_id,
        agent_run_id,
        "tool_start",
        "test",
        {
            "tool_call_id": "call_generate",
            "tool": "generate_namelist",
            "input": {},
        },
    )
    append_trace_event(
        project_id,
        conversation_id,
        agent_run_id,
        "tool_end",
        "test",
        {
            "tool_call_id": "call_generate",
            "tool": "generate_namelist",
            "status": "success",
            "output": {
                "status": "succeeded",
                "params_used": {
                    "max_dom": 3,
                    "dx": [9000, 3000, 1000],
                    "time_step": 45,
                    "physics": {"mp_physics": 8},
                },
            },
        },
    )
    complete_agent_run(project_id, conversation_id, agent_run_id)

    registry = SkillRegistry(tmp_path / "knowledge")
    candidate = ExperienceDistiller(registry=registry).distill(
        project_id,
        conversation_id,
        agent_run_id,
    )

    assert candidate is not None
    assert candidate["recommended_params"]["mp_physics"] == 8
    assert candidate["recommended_params"]["time_step"] == 45
    assert candidate["conditions"]["inner_dx_m"] == 1000
