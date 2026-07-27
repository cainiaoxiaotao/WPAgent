"""Trace and AgentRun query service."""

from __future__ import annotations

from typing import Any

from app.common.agent_run import AgentRunManager
from app.common.trace import TraceManager


# 列出指定 Conversation 下的所有 AgentRun。
def list_agent_runs(project_id: str, conversation_id: str) -> list[dict[str, Any]]:
    agent_runs: list[dict[str, Any]] = []
    for agent_run_id in AgentRunManager.list_agent_runs(project_id, conversation_id):
        agent_run = AgentRunManager.get_agent_run(
            project_id,
            conversation_id,
            agent_run_id,
        )
        if agent_run is not None:
            agent_runs.append(agent_run.to_dict())
    return agent_runs


# 读取一个 AgentRun 对应的 Trace 索引和全部事件。
def get_agent_run_trace(
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
) -> dict[str, Any]:
    trace = TraceManager.get_trace(project_id, conversation_id, agent_run_id)
    if trace is None:
        raise KeyError(agent_run_id)
    events = TraceManager.read_events(project_id, conversation_id, agent_run_id)
    return {
        "trace": trace.to_dict(),
        "events": [event.to_dict() for event in events],
    }
