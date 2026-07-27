"""Trace helpers for runtime runs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from app.common.trace import TraceManager


EmitCallback = Callable[[str, dict[str, Any] | None], None]


@dataclass
class RuntimeTraceHandle:
    """当前 Runtime 绑定的新生命周期 Trace 句柄。"""

    project_id: str
    conversation_id: str
    agent_run_id: str
    trace_id: str

    @property
    def run_id(self) -> str:
        return self.trace_id

    def finalize(
        self,
        status: str,
        final_response: str = "",
        error: str | None = None,
    ) -> None:
        metadata: dict[str, Any] = {
            "runtime_status": status,
            "final_response_preview": final_response[:1000],
        }
        if error:
            metadata["error"] = error
        TraceManager.update_trace(
            self.project_id,
            self.conversation_id,
            self.agent_run_id,
            {"metadata": metadata},
        )
        TraceManager.append_event(
            self.project_id,
            self.conversation_id,
            self.agent_run_id,
            "trace_finalized",
            "runtime",
            metadata,
        )

    def record_skill_transition(self, payload: dict[str, Any]) -> None:
        """Append one atomic Skill and tool-set transition to the Trace."""
        TraceManager.append_event(
            self.project_id,
            self.conversation_id,
            self.agent_run_id,
            "skill_transition",
            "runtime",
            payload,
        )


# 绑定一次 Runtime run 到新的 AgentRun Trace，并通知前端 trace 已开始。
def start_trace(
    *,
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
    user_input: str,
    provider_config: Any,
    system_prompt: str,
    tool_schemas: list[dict[str, Any]],
    emit: EmitCallback,
) -> RuntimeTraceHandle | None:
    """Return the lifecycle Trace handle for this AgentRun."""
    if not (project_id and conversation_id and agent_run_id):
        emit("trace_started", {
            "project_id": project_id or "default",
            "conversation_id": conversation_id or "",
            "agent_run_id": agent_run_id or "",
            "trace_id": "",
            "runtime_trace": "disabled",
        })
        return None

    trace = TraceManager.get_trace(project_id, conversation_id, agent_run_id)
    if trace is None:
        trace = TraceManager.create_trace(
            project_id,
            conversation_id,
            agent_run_id,
            agent_run_id,
        )

    TraceManager.update_trace(
        project_id,
        conversation_id,
        agent_run_id,
        {
            "metadata": {
                "user_input_preview": user_input[:1000],
                "model": provider_config.model,
                "provider": provider_config.provider,
                "tool_count": len(tool_schemas),
                "system_prompt_length": len(system_prompt or ""),
            }
        },
    )

    emit("trace_started", {
        "trace_id": trace.trace_id,
        "agent_run_id": agent_run_id,
        "project_id": project_id,
        "conversation_id": conversation_id,
    })
    return RuntimeTraceHandle(
        project_id=project_id,
        conversation_id=conversation_id,
        agent_run_id=agent_run_id,
        trace_id=trace.trace_id,
    )
