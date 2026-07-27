"""WorkflowStepManager — 数值模拟工作流步骤管理。"""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any

from app.common.conversation import ConversationManager
from app.common.lifecycle_ids import is_placeholder_lifecycle_id
from app.common.log_events import log_lifecycle_created, log_lifecycle_transition
from app.common.models import WorkflowStep
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager


_WORKFLOW_STEP_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
WORKFLOW_STEP_LIFECYCLE_STATUSES = frozenset(
    {"pending", "running", "completed", "failed", "blocked", "skipped"}
)
WORKFLOW_STEP_ALLOWED_TRANSITIONS = {
    "pending": frozenset({"running", "blocked", "skipped"}),
    "running": frozenset({"blocked", "completed", "skipped"}),
    "blocked": frozenset({"running", "failed", "skipped"}),
    "completed": frozenset({"running"}),
    "failed": frozenset(),
    "skipped": frozenset(),
}
_TERMINAL_SIMULATION_CASE_STATUSES = frozenset(
    {"completed", "failed", "cancelled"}
)


# 校验 WorkflowStep 状态是否允许从当前状态切换到目标状态。
def validate_workflow_step_transition(
    previous_status: str,
    target_status: str,
) -> None:
    """拒绝会破坏工作流语义的状态跳转。"""
    if previous_status == target_status:
        return
    allowed_targets = WORKFLOW_STEP_ALLOWED_TRANSITIONS.get(previous_status)
    if allowed_targets is None or target_status not in allowed_targets:
        raise ValueError(
            "不允许的 WorkflowStep 状态转换: "
            f"{previous_status} -> {target_status}"
        )


class WorkflowStepManager:
    """SimulationCase 下的 WorkflowStep CRUD。"""

    @staticmethod
    def _validate_workflow_step_id(workflow_step_id: str) -> None:
        if is_placeholder_lifecycle_id(workflow_step_id):
            raise ValueError("workflow_step_id 不能是 none/null/无 等占位值。")
        if not _WORKFLOW_STEP_ID_PATTERN.fullmatch(workflow_step_id):
            raise ValueError(
                "workflow_step_id 必须以字母或数字开头，只能包含字母、数字、"
                "下划线、短横线和点，长度不超过 128 个字符。"
            )

    @staticmethod
    def _validate_string_list(value: list[str], field_name: str) -> None:
        """校验 WorkflowStep 中保存 ID 或 Skill 名称的字符串列表字段。"""
        if not isinstance(value, list) or any(
            not isinstance(item, str) or not item.strip() for item in value
        ):
            raise ValueError(f"{field_name} 必须是非空字符串组成的数组。")

    @classmethod
    def _validate_workflow_step_values(
        cls,
        *,
        order_index: int,
        title: str,
        description: str,
        skill_refs: list[str],
        lifecycle_status: str,
        status_reason: str,
        depends_on_step_ids: list[str],
        input_artifact_ids: list[str],
        output_artifact_ids: list[str],
        metadata: dict[str, Any],
        started_at: str | None,
        completed_at: str | None,
    ) -> None:
        """校验写入持久化 WorkflowStep 的字段类型和生命周期状态。"""
        if isinstance(order_index, bool) or not isinstance(order_index, int) or order_index < 1:
            raise ValueError("order_index 必须是大于 0 的整数。")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("title 必须是非空字符串。")
        if not isinstance(description, str):
            raise ValueError("description 必须是字符串。")
        if (
            not isinstance(lifecycle_status, str)
            or lifecycle_status not in WORKFLOW_STEP_LIFECYCLE_STATUSES
        ):
            raise ValueError(f"不支持的 WorkflowStep 状态: {lifecycle_status}")
        if not isinstance(status_reason, str):
            raise ValueError("status_reason 必须是字符串。")
        if not isinstance(metadata, dict):
            raise ValueError("metadata 必须是对象。")
        for field_name, value in (
            ("skill_refs", skill_refs),
            ("depends_on_step_ids", depends_on_step_ids),
            ("input_artifact_ids", input_artifact_ids),
            ("output_artifact_ids", output_artifact_ids),
        ):
            cls._validate_string_list(value, field_name)
        for field_name, value in (
            ("started_at", started_at),
            ("completed_at", completed_at),
        ):
            if value is not None and not isinstance(value, str):
                raise ValueError(f"{field_name} 必须是字符串或 null。")

    @staticmethod
    def _steps_path(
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
            "workflow_steps.json",
        )

    @classmethod
    def _ensure_parent_exists(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
    ) -> None:
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        SimulationCaseManager._validate_simulation_case_id(simulation_case_id)
        if ProjectManager.get_project(project_id) is None:
            raise ValueError(f"project_id 不存在: {project_id}")
        if ConversationManager.get_conversation(project_id, conversation_id) is None:
            raise ValueError(f"conversation_id 不存在: {conversation_id}")
        if (
            SimulationCaseManager.get_simulation_case(
                project_id,
                conversation_id,
                simulation_case_id,
            )
            is None
        ):
            raise ValueError(f"simulation_case_id 不存在: {simulation_case_id}")

    @classmethod
    def _load_steps(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
    ) -> list[WorkflowStep]:
        data = StateManager.load_json(
            *cls._steps_path(project_id, conversation_id, simulation_case_id)
        )
        if data is None:
            return []
        if not isinstance(data, list):
            raise ValueError("workflow_steps.json 必须是数组。")
        steps = [WorkflowStep.from_dict(item) for item in data]
        return sorted(steps, key=lambda s: (s.order_index, s.workflow_step_id))

    @classmethod
    def _save_steps(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        steps: list[WorkflowStep],
    ) -> None:
        ordered_steps = sorted(steps, key=lambda s: (s.order_index, s.workflow_step_id))
        StateManager.save_json(
            [step.to_dict() for step in ordered_steps],
            *cls._steps_path(project_id, conversation_id, simulation_case_id),
        )

    @classmethod
    def create_workflow_step(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        workflow_step_id: str,
        order_index: int,
        metadata: dict[str, Any] | None = None,
        *,
        title: str | None = None,
        description: str = "",
        skill_refs: list[str] | None = None,
        lifecycle_status: str = "pending",
        status_reason: str = "",
        depends_on_step_ids: list[str] | None = None,
        input_artifact_ids: list[str] | None = None,
        output_artifact_ids: list[str] | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
        make_active: bool = True,
    ) -> WorkflowStep:
        """创建新工作流步骤。如果已存在，加载并返回已有步骤。"""
        cls._ensure_parent_exists(project_id, conversation_id, simulation_case_id)
        cls._validate_workflow_step_id(workflow_step_id)

        existing = cls.get_workflow_step(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
        )
        if existing:
            if make_active:
                SimulationCaseManager.update_simulation_case(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    {"active_workflow_step_id": workflow_step_id},
                )
            return existing

        simulation_case = SimulationCaseManager.get_simulation_case(
            project_id,
            conversation_id,
            simulation_case_id,
        )
        if (
            simulation_case is not None
            and simulation_case.lifecycle_status
            in _TERMINAL_SIMULATION_CASE_STATUSES
        ):
            raise ValueError(
                "不能向终态 SimulationCase 创建新的 WorkflowStep: "
                f"{simulation_case.lifecycle_status}"
            )

        resolved_title = workflow_step_id if title is None else title
        resolved_skill_refs = [] if skill_refs is None else skill_refs
        resolved_depends_on_step_ids = (
            [] if depends_on_step_ids is None else depends_on_step_ids
        )
        resolved_input_artifact_ids = (
            [] if input_artifact_ids is None else input_artifact_ids
        )
        resolved_output_artifact_ids = (
            [] if output_artifact_ids is None else output_artifact_ids
        )
        resolved_metadata = {} if metadata is None else metadata
        cls._validate_workflow_step_values(
            order_index=order_index,
            title=resolved_title,
            description=description,
            skill_refs=resolved_skill_refs,
            lifecycle_status=lifecycle_status,
            status_reason=status_reason,
            depends_on_step_ids=resolved_depends_on_step_ids,
            input_artifact_ids=resolved_input_artifact_ids,
            output_artifact_ids=resolved_output_artifact_ids,
            metadata=resolved_metadata,
            started_at=started_at,
            completed_at=completed_at,
        )

        step = WorkflowStep(
            workflow_step_id=workflow_step_id,
            project_id=project_id,
            conversation_id=conversation_id,
            simulation_case_id=simulation_case_id,
            order_index=order_index,
            title=resolved_title,
            description=description,
            skill_refs=resolved_skill_refs,
            lifecycle_status=lifecycle_status,
            status_reason=status_reason,
            depends_on_step_ids=resolved_depends_on_step_ids,
            input_artifact_ids=resolved_input_artifact_ids,
            output_artifact_ids=resolved_output_artifact_ids,
            metadata=resolved_metadata,
            started_at=started_at,
            completed_at=completed_at,
        )
        steps = cls._load_steps(project_id, conversation_id, simulation_case_id)
        steps.append(step)
        cls._save_steps(project_id, conversation_id, simulation_case_id, steps)

        if make_active:
            SimulationCaseManager.update_simulation_case(
                project_id,
                conversation_id,
                simulation_case_id,
                {"active_workflow_step_id": workflow_step_id},
            )
        log_lifecycle_created(
            "WorkflowStep",
            workflow_step_id,
            lifecycle_status,
            simulation_case_id=simulation_case_id,
        )
        return step

    @classmethod
    def get_workflow_step(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        workflow_step_id: str,
    ) -> WorkflowStep | None:
        """按 ID 获取工作流步骤。"""
        cls._ensure_parent_exists(project_id, conversation_id, simulation_case_id)
        cls._validate_workflow_step_id(workflow_step_id)
        for step in cls._load_steps(project_id, conversation_id, simulation_case_id):
            if step.workflow_step_id == workflow_step_id:
                return step
        return None

    @classmethod
    def list_workflow_steps(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
    ) -> list[WorkflowStep]:
        """列出 SimulationCase 下的所有工作流步骤。"""
        cls._ensure_parent_exists(project_id, conversation_id, simulation_case_id)
        return cls._load_steps(project_id, conversation_id, simulation_case_id)

    @classmethod
    def update_workflow_step(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        workflow_step_id: str,
        updates: dict[str, Any],
    ) -> WorkflowStep | None:
        """更新工作流步骤信息。"""
        cls._ensure_parent_exists(project_id, conversation_id, simulation_case_id)
        cls._validate_workflow_step_id(workflow_step_id)
        steps = cls._load_steps(project_id, conversation_id, simulation_case_id)
        target: WorkflowStep | None = None
        for step in steps:
            if step.workflow_step_id == workflow_step_id:
                target = step
                break
        if target is None:
            return None

        candidate_values = {
            "order_index": updates.get("order_index", target.order_index),
            "title": updates.get("title", target.title),
            "description": updates.get("description", target.description),
            "skill_refs": updates.get("skill_refs", target.skill_refs),
            "lifecycle_status": updates.get("lifecycle_status", target.lifecycle_status),
            "status_reason": updates.get("status_reason", target.status_reason),
            "depends_on_step_ids": updates.get(
                "depends_on_step_ids", target.depends_on_step_ids
            ),
            "input_artifact_ids": updates.get(
                "input_artifact_ids", target.input_artifact_ids
            ),
            "output_artifact_ids": updates.get(
                "output_artifact_ids", target.output_artifact_ids
            ),
            "metadata": updates.get("metadata", target.metadata),
            "started_at": updates.get("started_at", target.started_at),
            "completed_at": updates.get("completed_at", target.completed_at),
        }
        cls._validate_workflow_step_values(**candidate_values)

        previous_status = target.lifecycle_status
        validate_workflow_step_transition(
            previous_status,
            candidate_values["lifecycle_status"],
        )
        for field_name in (
            "order_index",
            "title",
            "description",
            "skill_refs",
            "lifecycle_status",
            "status_reason",
            "depends_on_step_ids",
            "input_artifact_ids",
            "output_artifact_ids",
            "started_at",
            "completed_at",
        ):
            if field_name in updates:
                setattr(target, field_name, updates[field_name])
        if "metadata" in updates:
            target.metadata.update(updates["metadata"])
        target.updated_at = datetime.now().isoformat()
        cls._save_steps(project_id, conversation_id, simulation_case_id, steps)
        log_lifecycle_transition(
            "WorkflowStep",
            workflow_step_id,
            previous_status,
            target.lifecycle_status,
        )
        return target
