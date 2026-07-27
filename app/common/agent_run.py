"""AgentRunManager — Agent 后台运行记录管理。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any

from app.common.conversation import ConversationManager
from app.common.log_events import log_lifecycle_created, log_lifecycle_transition
from app.common.models import AgentRun
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager


_AGENT_RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
AGENT_RUN_LIFECYCLE_STATUSES = frozenset({
    "queued",
    "running",
    "cancelling",
    "completed",
    "failed",
    "cancelled",
    "orphaned",
})
AGENT_RUN_ALLOWED_TRANSITIONS = {
    "queued": frozenset({"running", "cancelling", "failed", "cancelled", "orphaned"}),
    "running": frozenset({"cancelling", "completed", "failed", "cancelled", "orphaned"}),
    "cancelling": frozenset({"cancelled", "failed", "orphaned"}),
    "completed": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
    "orphaned": frozenset(),
}


# 校验 AgentRun 是否允许从当前状态切换到目标状态。
def validate_agent_run_transition(previous_status: str, target_status: str) -> None:
    """保证后台运行状态与线程实际生命周期一致。"""
    if previous_status == target_status:
        return
    allowed_targets = AGENT_RUN_ALLOWED_TRANSITIONS.get(previous_status)
    if allowed_targets is None or target_status not in allowed_targets:
        raise ValueError(
            f"不允许的 AgentRun 状态转换: {previous_status} -> {target_status}"
        )


class AgentRunManager:
    """Conversation 下的一次 Agent 后台运行 CRUD。"""

    @staticmethod
    def _validate_agent_run_id(agent_run_id: str) -> None:
        if not _AGENT_RUN_ID_PATTERN.fullmatch(agent_run_id):
            raise ValueError(
                "agent_run_id 必须以字母或数字开头，只能包含字母、数字、"
                "下划线、短横线和点，长度不超过 128 个字符。"
            )

    @staticmethod
    def _validate_lifecycle_status(lifecycle_status: str) -> None:
        """校验 AgentRun 生命周期状态。"""
        if lifecycle_status not in AGENT_RUN_LIFECYCLE_STATUSES:
            raise ValueError(f"不支持的 AgentRun 状态: {lifecycle_status}")

    @staticmethod
    def _run_dir(project_id: str, conversation_id: str) -> Path:
        return StateManager._resolve(
            project_id,
            "conversations",
            conversation_id,
            "agent_runs",
        )

    @staticmethod
    def _run_path(
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
    ) -> tuple[str, ...]:
        return (
            project_id,
            "conversations",
            conversation_id,
            "agent_runs",
            f"{agent_run_id}.json",
        )

    @classmethod
    def _ensure_refs_exist(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str | None = None,
        workflow_step_id: str | None = None,
    ) -> None:
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        if ProjectManager.get_project(project_id) is None:
            raise ValueError(f"project_id 不存在: {project_id}")
        if ConversationManager.get_conversation(project_id, conversation_id) is None:
            raise ValueError(f"conversation_id 不存在: {conversation_id}")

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
    def create_agent_run(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
        metadata: dict[str, Any] | None = None,
        *,
        simulation_case_id: str | None = None,
        workflow_step_id: str | None = None,
        lifecycle_status: str = "running",
        trigger_type: str = "user_message",
        trace_id: str | None = None,
        result_summary: str = "",
        error: dict[str, Any] | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
    ) -> AgentRun:
        """创建新 AgentRun。如果已存在，加载并返回已有记录。"""
        cls._validate_agent_run_id(agent_run_id)
        cls._validate_lifecycle_status(lifecycle_status)
        cls._ensure_refs_exist(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
        )
        existing = cls.get_agent_run(project_id, conversation_id, agent_run_id)
        if existing:
            return existing

        now = datetime.now().isoformat()
        agent_run = AgentRun(
            agent_run_id=agent_run_id,
            project_id=project_id,
            conversation_id=conversation_id,
            simulation_case_id=simulation_case_id,
            workflow_step_id=workflow_step_id,
            lifecycle_status=lifecycle_status,
            trigger_type=trigger_type,
            trace_id=trace_id,
            result_summary=result_summary,
            error=error,
            metadata=metadata or {},
            started_at=started_at or now,
            completed_at=completed_at,
        )
        StateManager.save_json(
            agent_run.to_dict(),
            *cls._run_path(project_id, conversation_id, agent_run_id),
        )
        log_lifecycle_created(
            "AgentRun",
            agent_run_id,
            lifecycle_status,
            trigger_type=trigger_type,
            conversation_id=conversation_id,
        )
        return agent_run

    @classmethod
    def get_agent_run(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
    ) -> AgentRun | None:
        """按 ID 获取 AgentRun。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        cls._validate_agent_run_id(agent_run_id)
        data = StateManager.load_json(
            *cls._run_path(project_id, conversation_id, agent_run_id)
        )
        if data is None:
            return None
        if not isinstance(data, dict):
            raise ValueError("agent_run 文件必须是对象。")
        return AgentRun.from_dict(data)

    @classmethod
    def list_agent_runs(
        cls,
        project_id: str,
        conversation_id: str,
    ) -> list[str]:
        """列出 Conversation 下所有 AgentRun ID。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        agent_run_ids: list[str] = []
        for path in cls._run_dir(project_id, conversation_id).glob("*.json"):
            agent_run_ids.append(path.stem)
        return sorted(agent_run_ids)

    @classmethod
    def update_agent_run(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
        updates: dict[str, Any],
    ) -> AgentRun | None:
        """更新 AgentRun 记录。"""
        agent_run = cls.get_agent_run(project_id, conversation_id, agent_run_id)
        if agent_run is None:
            return None

        previous_status = agent_run.lifecycle_status
        target_status = updates.get("lifecycle_status", previous_status)
        cls._validate_lifecycle_status(target_status)
        validate_agent_run_transition(previous_status, target_status)
        for field_name in (
            "simulation_case_id",
            "workflow_step_id",
            "lifecycle_status",
            "trigger_type",
            "trace_id",
            "result_summary",
            "error",
            "started_at",
            "completed_at",
        ):
            if field_name in updates:
                setattr(agent_run, field_name, updates[field_name])
        if "metadata" in updates:
            agent_run.metadata.update(updates["metadata"])

        cls._ensure_refs_exist(
            agent_run.project_id,
            agent_run.conversation_id,
            agent_run.simulation_case_id,
            agent_run.workflow_step_id,
        )
        agent_run.updated_at = datetime.now().isoformat()
        StateManager.save_json(
            agent_run.to_dict(),
            *cls._run_path(project_id, conversation_id, agent_run_id),
        )
        log_lifecycle_transition(
            "AgentRun",
            agent_run_id,
            previous_status,
            agent_run.lifecycle_status,
        )
        return agent_run

    @classmethod
    def complete_agent_run(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
        *,
        result_summary: str = "",
    ) -> AgentRun | None:
        """将 AgentRun 标记为 completed。"""
        return cls.update_agent_run(
            project_id,
            conversation_id,
            agent_run_id,
            {
                "lifecycle_status": "completed",
                "result_summary": result_summary,
                "completed_at": datetime.now().isoformat(),
            },
        )

    @classmethod
    def fail_agent_run(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
        error: dict[str, Any],
    ) -> AgentRun | None:
        """将 AgentRun 标记为 failed。"""
        return cls.update_agent_run(
            project_id,
            conversation_id,
            agent_run_id,
            {
                "lifecycle_status": "failed",
                "error": error,
                "completed_at": datetime.now().isoformat(),
            },
        )
