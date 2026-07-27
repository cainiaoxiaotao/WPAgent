"""TraceManager — AgentRun 轨迹索引与事件流管理。"""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any

from app.common.agent_run import AgentRunManager
from app.common.conversation import ConversationManager
from app.common.models import Trace, TraceEvent
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager


_TRACE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_EVENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


class TraceManager:
    """AgentRun 下的 Trace 索引与 events.jsonl 事件流管理。"""

    @staticmethod
    def _validate_trace_id(trace_id: str) -> None:
        if not _TRACE_ID_PATTERN.fullmatch(trace_id):
            raise ValueError(
                "trace_id 必须以字母或数字开头，只能包含字母、数字、"
                "下划线、短横线和点，长度不超过 128 个字符。"
            )

    @staticmethod
    def _validate_event_id(event_id: str) -> None:
        if not _EVENT_ID_PATTERN.fullmatch(event_id):
            raise ValueError(
                "event_id 必须以字母或数字开头，只能包含字母、数字、"
                "下划线、短横线和点，长度不超过 128 个字符。"
            )

    @staticmethod
    def _trace_dir(
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
    ) -> tuple[str, ...]:
        return (
            project_id,
            "conversations",
            conversation_id,
            "agent_runs",
            agent_run_id,
            "trace",
        )

    @classmethod
    def _trace_path(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
    ) -> tuple[str, ...]:
        return (*cls._trace_dir(project_id, conversation_id, agent_run_id), "trace.json")

    @classmethod
    def _events_path(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
    ) -> tuple[str, ...]:
        return (
            *cls._trace_dir(project_id, conversation_id, agent_run_id),
            "events.jsonl",
        )

    @classmethod
    def _ensure_refs_exist(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
        simulation_case_id: str | None = None,
        workflow_step_id: str | None = None,
    ) -> None:
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        AgentRunManager._validate_agent_run_id(agent_run_id)
        if ProjectManager.get_project(project_id) is None:
            raise ValueError(f"project_id 不存在: {project_id}")
        if ConversationManager.get_conversation(project_id, conversation_id) is None:
            raise ValueError(f"conversation_id 不存在: {conversation_id}")
        if AgentRunManager.get_agent_run(project_id, conversation_id, agent_run_id) is None:
            raise ValueError(f"agent_run_id 不存在: {agent_run_id}")

        if simulation_case_id is None:
            if workflow_step_id is not None:
                raise ValueError("设置 workflow_step_id 时必须提供 simulation_case_id。")
            return

        SimulationCaseManager._validate_simulation_case_id(simulation_case_id)
        if (
            SimulationCaseManager.get_simulation_case(
                project_id,
                conversation_id,
                simulation_case_id,
            )
            is None
        ):
            raise ValueError(f"simulation_case_id 不存在: {simulation_case_id}")

        if workflow_step_id is None:
            return

        WorkflowStepManager._validate_workflow_step_id(workflow_step_id)
        if (
            WorkflowStepManager.get_workflow_step(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
            )
            is None
        ):
            raise ValueError(f"workflow_step_id 不存在: {workflow_step_id}")

    @classmethod
    def create_trace(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
        trace_id: str,
        metadata: dict[str, Any] | None = None,
        *,
        simulation_case_id: str | None = None,
        workflow_step_id: str | None = None,
    ) -> Trace:
        """创建 Trace 索引。如果已存在，加载并返回已有 Trace。"""
        cls._validate_trace_id(trace_id)
        cls._ensure_refs_exist(
            project_id,
            conversation_id,
            agent_run_id,
            simulation_case_id,
            workflow_step_id,
        )
        existing = cls.get_trace(project_id, conversation_id, agent_run_id)
        if existing:
            return existing

        trace = Trace(
            trace_id=trace_id,
            project_id=project_id,
            conversation_id=conversation_id,
            agent_run_id=agent_run_id,
            simulation_case_id=simulation_case_id,
            workflow_step_id=workflow_step_id,
            metadata=metadata or {},
        )
        StateManager.save_json(
            trace.to_dict(),
            *cls._trace_path(project_id, conversation_id, agent_run_id),
        )
        AgentRunManager.update_agent_run(
            project_id,
            conversation_id,
            agent_run_id,
            {"trace_id": trace_id},
        )
        return trace

    @classmethod
    def get_trace(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
    ) -> Trace | None:
        """读取 AgentRun 下的 Trace 索引。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        AgentRunManager._validate_agent_run_id(agent_run_id)
        data = StateManager.load_json(
            *cls._trace_path(project_id, conversation_id, agent_run_id)
        )
        if data is None:
            return None
        if not isinstance(data, dict):
            raise ValueError("trace.json 必须是对象。")
        return Trace.from_dict(data)

    @classmethod
    def update_trace(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
        updates: dict[str, Any],
    ) -> Trace | None:
        """更新 Trace 索引。"""
        trace = cls.get_trace(project_id, conversation_id, agent_run_id)
        if trace is None:
            return None

        for field_name in ("simulation_case_id", "workflow_step_id"):
            if field_name in updates:
                setattr(trace, field_name, updates[field_name])
        if "metadata" in updates:
            trace.metadata.update(updates["metadata"])

        cls._ensure_refs_exist(
            project_id,
            conversation_id,
            agent_run_id,
            trace.simulation_case_id,
            trace.workflow_step_id,
        )
        trace.updated_at = datetime.now().isoformat()
        StateManager.save_json(
            trace.to_dict(),
            *cls._trace_path(project_id, conversation_id, agent_run_id),
        )
        return trace

    @classmethod
    def append_event(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
        event_type: str,
        source: str,
        payload: dict[str, Any] | None = None,
        *,
        event_id: str | None = None,
        timestamp: str | None = None,
    ) -> TraceEvent:
        """向 events.jsonl 追加一条事件。"""
        trace = cls.get_trace(project_id, conversation_id, agent_run_id)
        if trace is None:
            raise ValueError("追加事件前必须先创建 Trace。")

        sequence = cls.next_sequence(project_id, conversation_id, agent_run_id)
        resolved_event_id = event_id or f"evt_{sequence:06d}"
        cls._validate_event_id(resolved_event_id)
        event = TraceEvent(
            event_id=resolved_event_id,
            sequence=sequence,
            timestamp=timestamp or datetime.now().isoformat(),
            event_type=event_type,
            source=source,
            payload=payload or {},
        )
        StateManager.append_jsonl(
            event.to_dict(),
            *cls._events_path(project_id, conversation_id, agent_run_id),
        )
        cls.update_trace(
            project_id,
            conversation_id,
            agent_run_id,
            {"metadata": {}},
        )
        return event

    @classmethod
    def read_events(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
    ) -> list[TraceEvent]:
        """读取 Trace 的全部事件，按 sequence 排序。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        AgentRunManager._validate_agent_run_id(agent_run_id)
        records = StateManager.read_jsonl(
            *cls._events_path(project_id, conversation_id, agent_run_id)
        )
        events = [TraceEvent.from_dict(record) for record in records]
        return sorted(events, key=lambda event: event.sequence)

    @classmethod
    def next_sequence(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
    ) -> int:
        """返回下一条 TraceEvent 的 sequence。"""
        events = cls.read_events(project_id, conversation_id, agent_run_id)
        if not events:
            return 1
        return max(event.sequence for event in events) + 1
