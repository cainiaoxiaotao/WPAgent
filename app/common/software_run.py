"""SoftwareRunManager — 软件运行生命周期管理。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any

from app.common.conversation import ConversationManager
from app.common.artifact import ArtifactManager
from app.common.config_version import ConfigVersionManager
from app.common.external_ref import ExternalRefManager
from app.common.log_events import log_lifecycle_created, log_lifecycle_transition
from app.common.models import SoftwareRun
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager
from app.common.lifecycle_ids import is_placeholder_lifecycle_id


_SOFTWARE_RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
SOFTWARE_RUN_LIFECYCLE_STATUSES = frozenset(
    {"pending", "running", "completed", "failed", "cancelled"}
)
SOFTWARE_RUN_ALLOWED_TRANSITIONS = {
    "pending": frozenset({"running", "failed", "cancelled"}),
    "running": frozenset({"completed", "failed", "cancelled"}),
    "completed": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
}


# 校验 SoftwareRun 是否允许从当前状态切换到目标状态。
def validate_software_run_transition(previous_status: str, target_status: str) -> None:
    """校验软件运行状态跳转；终态不能回退，重试必须创建新 SoftwareRun。"""
    if previous_status == target_status:
        return
    allowed_targets = SOFTWARE_RUN_ALLOWED_TRANSITIONS.get(previous_status)
    if allowed_targets is None or target_status not in allowed_targets:
        raise ValueError(
            f"不允许的 SoftwareRun 状态转换: {previous_status} -> {target_status}"
        )


class SoftwareRunManager:
    """WorkflowStep 下的一次软件运行 CRUD。"""

    @staticmethod
    def _validate_software_run_id(software_run_id: str) -> None:
        if is_placeholder_lifecycle_id(software_run_id):
            raise ValueError("software_run_id 不能是 none/null/无 等占位值。")
        if not _SOFTWARE_RUN_ID_PATTERN.fullmatch(software_run_id):
            raise ValueError(
                "software_run_id 必须以字母或数字开头，只能包含字母、数字、"
                "下划线、短横线和点，长度不超过 128 个字符。"
            )

    @staticmethod
    def _validate_string_ids(values: list[str], field_name: str) -> None:
        """校验 SoftwareRun 的关联 ID 列表。"""
        if not isinstance(values, list) or any(
            not isinstance(value, str) or not value.strip() for value in values
        ):
            raise ValueError(f"{field_name} 必须是非空字符串组成的数组。")

    @classmethod
    def _validate_related_records(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        *,
        lifecycle_status: str,
        config_version_ids: list[str],
        input_artifact_ids: list[str],
        output_artifact_ids: list[str],
        log_artifact_ids: list[str],
        external_ref_ids: list[str],
    ) -> None:
        """校验状态和所有跨模型引用，避免保存悬空 ID。"""
        if lifecycle_status not in SOFTWARE_RUN_LIFECYCLE_STATUSES:
            raise ValueError(f"不支持的 SoftwareRun 状态: {lifecycle_status}")
        for field_name, values in (
            ("config_version_ids", config_version_ids),
            ("input_artifact_ids", input_artifact_ids),
            ("output_artifact_ids", output_artifact_ids),
            ("log_artifact_ids", log_artifact_ids),
            ("external_ref_ids", external_ref_ids),
        ):
            cls._validate_string_ids(values, field_name)
        for config_version_id in config_version_ids:
            if ConfigVersionManager.get_config_version(
                project_id, conversation_id, simulation_case_id, config_version_id
            ) is None:
                raise ValueError(f"config_version_id 不存在: {config_version_id}")
        for artifact_id in dict.fromkeys(
            [*input_artifact_ids, *output_artifact_ids, *log_artifact_ids]
        ):
            if ArtifactManager.get_artifact(
                project_id, conversation_id, simulation_case_id, artifact_id
            ) is None:
                raise ValueError(f"artifact_id 不存在: {artifact_id}")
        for external_ref_id in external_ref_ids:
            if ExternalRefManager.get_external_ref(
                project_id, conversation_id, simulation_case_id, external_ref_id
            ) is None:
                raise ValueError(f"external_ref_id 不存在: {external_ref_id}")

    @staticmethod
    def _run_dir(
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
            "software_runs",
        )

    @staticmethod
    def _run_path(
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        software_run_id: str,
    ) -> tuple[str, ...]:
        return (
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
            simulation_case_id,
            "software_runs",
            f"{software_run_id}.json",
        )

    @classmethod
    def _ensure_parent_exists(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        workflow_step_id: str,
    ) -> None:
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        SimulationCaseManager._validate_simulation_case_id(simulation_case_id)
        WorkflowStepManager._validate_workflow_step_id(workflow_step_id)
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
    def create_software_run(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        workflow_step_id: str,
        software_run_id: str,
        software_name: str,
        metadata: dict[str, Any] | None = None,
        *,
        description: str = "",
        lifecycle_status: str = "pending",
        config_version_ids: list[str] | None = None,
        input_artifact_ids: list[str] | None = None,
        output_artifact_ids: list[str] | None = None,
        log_artifact_ids: list[str] | None = None,
        external_ref_ids: list[str] | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
    ) -> SoftwareRun:
        """创建新软件运行。如果已存在，加载并返回已有运行。"""
        cls._ensure_parent_exists(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
        )
        cls._validate_software_run_id(software_run_id)

        existing = cls.get_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
        )
        if existing:
            return existing

        for field_name, values in (
            ("config_version_ids", config_version_ids or []),
            ("input_artifact_ids", input_artifact_ids or []),
            ("output_artifact_ids", output_artifact_ids or []),
            ("log_artifact_ids", log_artifact_ids or []),
            ("external_ref_ids", external_ref_ids or []),
        ):
            cls._validate_string_ids(values, field_name)
        resolved_config_version_ids = list(dict.fromkeys(config_version_ids or []))
        resolved_input_artifact_ids = list(dict.fromkeys(input_artifact_ids or []))
        resolved_output_artifact_ids = list(dict.fromkeys(output_artifact_ids or []))
        resolved_log_artifact_ids = list(dict.fromkeys(log_artifact_ids or []))
        resolved_external_ref_ids = list(dict.fromkeys(external_ref_ids or []))
        cls._validate_related_records(
            project_id,
            conversation_id,
            simulation_case_id,
            lifecycle_status=lifecycle_status,
            config_version_ids=resolved_config_version_ids,
            input_artifact_ids=resolved_input_artifact_ids,
            output_artifact_ids=resolved_output_artifact_ids,
            log_artifact_ids=resolved_log_artifact_ids,
            external_ref_ids=resolved_external_ref_ids,
        )

        software_run = SoftwareRun(
            software_run_id=software_run_id,
            project_id=project_id,
            conversation_id=conversation_id,
            simulation_case_id=simulation_case_id,
            workflow_step_id=workflow_step_id,
            software_name=software_name,
            description=description,
            lifecycle_status=lifecycle_status,
            config_version_ids=resolved_config_version_ids,
            input_artifact_ids=resolved_input_artifact_ids,
            output_artifact_ids=resolved_output_artifact_ids,
            log_artifact_ids=resolved_log_artifact_ids,
            external_ref_ids=resolved_external_ref_ids,
            metadata=metadata or {},
            started_at=started_at,
            completed_at=completed_at,
        )
        StateManager.save_json(
            software_run.to_dict(),
            *cls._run_path(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run_id,
            ),
        )
        log_lifecycle_created(
            "SoftwareRun",
            software_run_id,
            lifecycle_status,
            software_name=software_name,
            workflow_step_id=workflow_step_id,
        )
        return software_run

    @classmethod
    def get_software_run(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        software_run_id: str,
    ) -> SoftwareRun | None:
        """按 ID 获取软件运行。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        SimulationCaseManager._validate_simulation_case_id(simulation_case_id)
        cls._validate_software_run_id(software_run_id)
        data = StateManager.load_json(
            *cls._run_path(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run_id,
            )
        )
        if data is None:
            return None
        return SoftwareRun.from_dict(data)

    @classmethod
    def list_software_runs(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
    ) -> list[str]:
        """列出 SimulationCase 下所有软件运行 ID。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        SimulationCaseManager._validate_simulation_case_id(simulation_case_id)
        software_run_ids: list[str] = []
        for path in cls._run_dir(
            project_id,
            conversation_id,
            simulation_case_id,
        ).glob("*.json"):
            software_run_ids.append(path.stem)
        return sorted(software_run_ids)

    @classmethod
    def update_software_run(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        software_run_id: str,
        updates: dict[str, Any],
    ) -> SoftwareRun | None:
        """更新软件运行信息。"""
        software_run = cls.get_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
        )
        if software_run is None:
            return None
        previous_status = software_run.lifecycle_status
        candidate_status = updates.get("lifecycle_status", previous_status)
        raw_lists = {
            "config_version_ids": updates.get(
                "config_version_ids", software_run.config_version_ids
            ),
            "input_artifact_ids": updates.get(
                "input_artifact_ids", software_run.input_artifact_ids
            ),
            "output_artifact_ids": updates.get(
                "output_artifact_ids", software_run.output_artifact_ids
            ),
            "log_artifact_ids": updates.get(
                "log_artifact_ids", software_run.log_artifact_ids
            ),
            "external_ref_ids": updates.get(
                "external_ref_ids", software_run.external_ref_ids
            ),
        }
        for field_name, values in raw_lists.items():
            cls._validate_string_ids(values, field_name)
        candidate_config_version_ids = list(dict.fromkeys(raw_lists["config_version_ids"]))
        candidate_input_artifact_ids = list(dict.fromkeys(raw_lists["input_artifact_ids"]))
        candidate_output_artifact_ids = list(dict.fromkeys(raw_lists["output_artifact_ids"]))
        candidate_log_artifact_ids = list(dict.fromkeys(raw_lists["log_artifact_ids"]))
        candidate_external_ref_ids = list(dict.fromkeys(raw_lists["external_ref_ids"]))
        validate_software_run_transition(previous_status, candidate_status)
        cls._validate_related_records(
            project_id,
            conversation_id,
            simulation_case_id,
            lifecycle_status=candidate_status,
            config_version_ids=candidate_config_version_ids,
            input_artifact_ids=candidate_input_artifact_ids,
            output_artifact_ids=candidate_output_artifact_ids,
            log_artifact_ids=candidate_log_artifact_ids,
            external_ref_ids=candidate_external_ref_ids,
        )
        updates = {
            **updates,
            "config_version_ids": candidate_config_version_ids,
            "input_artifact_ids": candidate_input_artifact_ids,
            "output_artifact_ids": candidate_output_artifact_ids,
            "log_artifact_ids": candidate_log_artifact_ids,
            "external_ref_ids": candidate_external_ref_ids,
        }
        for field_name in (
            "workflow_step_id",
            "software_name",
            "description",
            "lifecycle_status",
            "config_version_ids",
            "input_artifact_ids",
            "output_artifact_ids",
            "log_artifact_ids",
            "external_ref_ids",
            "started_at",
            "completed_at",
        ):
            if field_name in updates:
                setattr(software_run, field_name, updates[field_name])
        if "metadata" in updates:
            software_run.metadata.update(updates["metadata"])
        cls._ensure_parent_exists(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.workflow_step_id,
        )
        software_run.updated_at = datetime.now().isoformat()
        StateManager.save_json(
            software_run.to_dict(),
            *cls._run_path(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run_id,
            ),
        )
        log_lifecycle_transition(
            "SoftwareRun",
            software_run_id,
            previous_status,
            software_run.lifecycle_status,
        )
        return software_run
