"""SimulationCaseManager — 数值模拟案例管理。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any

from app.common.conversation import ConversationManager
from app.common.lifecycle_ids import is_placeholder_lifecycle_id
from app.common.log_events import log_lifecycle_created, log_lifecycle_transition
from app.common.models import SimulationCase
from app.common.project import ProjectManager
from app.common.state import StateManager


_SIMULATION_CASE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
SIMULATION_CASE_LIFECYCLE_STATUSES = frozenset({
    "planning",
    "ready",
    "running",
    "blocked",
    "failed",
    "completed",
    "cancelled",
})
SIMULATION_CASE_ALLOWED_TRANSITIONS = {
    "planning": frozenset({"ready", "running", "blocked", "cancelled"}),
    "ready": frozenset({"running", "blocked", "cancelled"}),
    "running": frozenset({"blocked", "failed", "completed", "cancelled"}),
    "blocked": frozenset({"planning", "ready", "running", "failed", "cancelled"}),
    "failed": frozenset(),
    "completed": frozenset({"running", "blocked"}),
    "cancelled": frozenset(),
}


# 校验 SimulationCase 是否允许从当前状态切换到目标状态。
def validate_simulation_case_transition(
    previous_status: str,
    target_status: str,
) -> None:
    """拒绝终态回退和其它会破坏案例语义的状态跳转。"""
    if previous_status == target_status:
        return
    allowed_targets = SIMULATION_CASE_ALLOWED_TRANSITIONS.get(previous_status)
    if allowed_targets is None or target_status not in allowed_targets:
        raise ValueError(
            "不允许的 SimulationCase 状态转换: "
            f"{previous_status} -> {target_status}"
        )


class SimulationCaseManager:
    """Conversation 下的数值模拟案例 CRUD。"""

    @staticmethod
    def _validate_simulation_case_id(simulation_case_id: str) -> None:
        if is_placeholder_lifecycle_id(simulation_case_id):
            raise ValueError("simulation_case_id 不能是 none/null/无 等占位值。")
        if not _SIMULATION_CASE_ID_PATTERN.fullmatch(simulation_case_id):
            raise ValueError(
                "simulation_case_id 必须以字母或数字开头，只能包含字母、数字、"
                "下划线、短横线和点，长度不超过 128 个字符。"
            )

    @staticmethod
    def _validate_lifecycle_status(lifecycle_status: str) -> None:
        """校验 SimulationCase 生命周期状态。"""
        if lifecycle_status not in SIMULATION_CASE_LIFECYCLE_STATUSES:
            raise ValueError(f"不支持的 SimulationCase 状态: {lifecycle_status}")

    @staticmethod
    def _case_dir(
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
    ) -> Path:
        return StateManager._resolve(
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
            simulation_case_id,
        )

    @staticmethod
    def _case_path(
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
    ) -> tuple[str, ...]:
        return (
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
            simulation_case_id,
            "case.json",
        )

    @classmethod
    def create_simulation_case(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        metadata: dict[str, Any] | None = None,
        *,
        title: str | None = None,
        objective: str = "",
        lifecycle_status: str = "planning",
        active_workflow_step_id: str | None = None,
        make_active: bool = True,
    ) -> SimulationCase:
        """创建新数值模拟案例。如果已存在，加载并返回已有案例。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        cls._validate_simulation_case_id(simulation_case_id)
        cls._validate_lifecycle_status(lifecycle_status)
        if ProjectManager.get_project(project_id) is None:
            raise ValueError(f"project_id 不存在: {project_id}")
        if ConversationManager.get_conversation(project_id, conversation_id) is None:
            raise ValueError(f"conversation_id 不存在: {conversation_id}")

        existing = cls.get_simulation_case(
            project_id,
            conversation_id,
            simulation_case_id,
        )
        if existing:
            if make_active:
                ConversationManager.update_conversation(
                    project_id,
                    conversation_id,
                    {"active_simulation_case_id": simulation_case_id},
                )
            return existing

        simulation_case = SimulationCase(
            simulation_case_id=simulation_case_id,
            project_id=project_id,
            conversation_id=conversation_id,
            title=title or simulation_case_id,
            objective=objective,
            lifecycle_status=lifecycle_status,
            active_workflow_step_id=active_workflow_step_id,
            metadata=metadata or {},
        )
        StateManager.save_json(
            simulation_case.to_dict(),
            *cls._case_path(project_id, conversation_id, simulation_case_id),
        )
        if make_active:
            ConversationManager.update_conversation(
                project_id,
                conversation_id,
                {"active_simulation_case_id": simulation_case_id},
            )
        log_lifecycle_created(
            "SimulationCase",
            simulation_case_id,
            lifecycle_status,
            conversation_id=conversation_id,
        )
        return simulation_case

    @classmethod
    def get_simulation_case(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
    ) -> SimulationCase | None:
        """按项目、对话和案例 ID 获取数值模拟案例。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        cls._validate_simulation_case_id(simulation_case_id)
        data = StateManager.load_json(
            *cls._case_path(project_id, conversation_id, simulation_case_id)
        )
        if data is None:
            return None
        return SimulationCase.from_dict(data)

    @classmethod
    def list_simulation_cases(
        cls,
        project_id: str,
        conversation_id: str,
    ) -> list[str]:
        """列出对话下所有数值模拟案例 ID。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        simulation_case_ids: list[str] = []
        for simulation_case_id in StateManager.list_subdirs(
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
        ):
            if StateManager.exists(
                project_id,
                "conversations",
                conversation_id,
                "simulation_cases",
                simulation_case_id,
                "case.json",
            ):
                simulation_case_ids.append(simulation_case_id)
        return simulation_case_ids

    @classmethod
    def get_simulation_case_root(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
    ) -> Path:
        """获取数值模拟案例根目录。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        cls._validate_simulation_case_id(simulation_case_id)
        return cls._case_dir(project_id, conversation_id, simulation_case_id)

    @classmethod
    def update_simulation_case(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        updates: dict[str, Any],
    ) -> SimulationCase | None:
        """更新数值模拟案例信息。"""
        simulation_case = cls.get_simulation_case(
            project_id,
            conversation_id,
            simulation_case_id,
        )
        if simulation_case is None:
            return None
        previous_status = simulation_case.lifecycle_status
        target_status = updates.get("lifecycle_status", previous_status)
        cls._validate_lifecycle_status(target_status)
        validate_simulation_case_transition(previous_status, target_status)
        for field_name in (
            "title",
            "objective",
            "lifecycle_status",
            "active_workflow_step_id",
        ):
            if field_name in updates:
                setattr(simulation_case, field_name, updates[field_name])
        if "metadata" in updates:
            simulation_case.metadata.update(updates["metadata"])
        simulation_case.updated_at = datetime.now().isoformat()
        StateManager.save_json(
            simulation_case.to_dict(),
            *cls._case_path(project_id, conversation_id, simulation_case_id),
        )
        log_lifecycle_transition(
            "SimulationCase",
            simulation_case_id,
            previous_status,
            simulation_case.lifecycle_status,
        )
        return simulation_case
