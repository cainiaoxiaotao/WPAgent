"""RuntimeContextManager — 运行时上下文快照管理。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.common.conversation import ConversationManager
from app.common.models import RuntimeContext
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager


class RuntimeContextManager:
    """当前 Agent 执行上下文的读写管理。

    RuntimeContext 只是运行时指针快照，不替代 Project、Conversation、
    SimulationCase 和 WorkflowStep 中的 active 指针与生命周期状态。
    """

    @staticmethod
    def _context_path(project_id: str, conversation_id: str) -> tuple[str, ...]:
        return (
            project_id,
            "conversations",
            conversation_id,
            "runtime_context.json",
        )

    @classmethod
    def _ensure_refs_exist(
        cls,
        project_id: str,
        conversation_id: str | None = None,
        simulation_case_id: str | None = None,
        workflow_step_id: str | None = None,
    ) -> None:
        ProjectManager._validate_project_id(project_id)
        if ProjectManager.get_project(project_id) is None:
            raise ValueError(f"project_id 不存在: {project_id}")

        if conversation_id is None:
            if simulation_case_id is not None or workflow_step_id is not None:
                raise ValueError(
                    "设置 simulation_case_id 或 workflow_step_id 时必须提供 "
                    "conversation_id。"
                )
            return

        ConversationManager._validate_conversation_id(conversation_id)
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
    def create_context(
        cls,
        project_id: str,
        conversation_id: str,
        *,
        simulation_case_id: str | None = None,
        workflow_step_id: str | None = None,
        active_skill_names: list[str] | None = None,
        active_tool_groups: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> RuntimeContext:
        """创建或覆盖当前 Conversation 的运行时上下文快照。"""
        cls._ensure_refs_exist(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
        )
        context = RuntimeContext(
            project_id=project_id,
            conversation_id=conversation_id,
            simulation_case_id=simulation_case_id,
            workflow_step_id=workflow_step_id,
            active_skill_names=active_skill_names or [],
            active_tool_groups=active_tool_groups or [],
            metadata=metadata or {},
        )
        StateManager.save_json(
            context.to_dict(),
            *cls._context_path(project_id, conversation_id),
        )
        return context

    @classmethod
    def get_context(
        cls,
        project_id: str,
        conversation_id: str,
    ) -> RuntimeContext | None:
        """读取当前 Conversation 的运行时上下文快照。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        data = StateManager.load_json(
            *cls._context_path(project_id, conversation_id)
        )
        if data is None:
            return None
        if not isinstance(data, dict):
            raise ValueError("runtime_context.json 必须是对象。")
        return RuntimeContext.from_dict(data)

    @classmethod
    def update_context(
        cls,
        project_id: str,
        conversation_id: str,
        updates: dict[str, Any],
    ) -> RuntimeContext | None:
        """更新当前 Conversation 的运行时上下文快照。"""
        context = cls.get_context(project_id, conversation_id)
        if context is None:
            return None

        for field_name in (
            "simulation_case_id",
            "workflow_step_id",
            "active_skill_names",
            "active_tool_groups",
        ):
            if field_name in updates:
                setattr(context, field_name, updates[field_name])
        if "metadata" in updates:
            context.metadata.update(updates["metadata"])

        cls._ensure_refs_exist(
            context.project_id,
            context.conversation_id,
            context.simulation_case_id,
            context.workflow_step_id,
        )
        context.updated_at = datetime.now().isoformat()
        StateManager.save_json(
            context.to_dict(),
            *cls._context_path(project_id, conversation_id),
        )
        return context

    @classmethod
    def clear_context(cls, project_id: str, conversation_id: str) -> None:
        """删除当前 Conversation 的运行时上下文快照。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        if StateManager.exists(*cls._context_path(project_id, conversation_id)):
            StateManager.delete_path(*cls._context_path(project_id, conversation_id))
