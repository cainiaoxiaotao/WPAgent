"""DownloadRunManager — 数据下载任务记录管理。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any

from app.common.conversation import ConversationManager
from app.common.artifact import ArtifactManager
from app.common.external_ref import ExternalRefManager
from app.common.log_events import log_lifecycle_created, log_lifecycle_transition
from app.common.models import DownloadRun
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager


_DOWNLOAD_RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
DOWNLOAD_RUN_LIFECYCLE_STATUSES = frozenset(
    {"pending", "running", "completed", "failed"}
)
DOWNLOAD_RUN_ALLOWED_TRANSITIONS = {
    "pending": frozenset({"running", "completed", "failed"}),
    "running": frozenset({"completed", "failed"}),
    "completed": frozenset(),
    "failed": frozenset(),
}


# 校验 DownloadRun 是否允许从当前状态切换到目标状态。
def validate_download_run_transition(previous_status: str, target_status: str) -> None:
    """拒绝下载终态回退；重新下载应创建新的 DownloadRun。"""
    if previous_status == target_status:
        return
    allowed_targets = DOWNLOAD_RUN_ALLOWED_TRANSITIONS.get(previous_status)
    if allowed_targets is None or target_status not in allowed_targets:
        raise ValueError(
            f"不允许的 DownloadRun 状态转换: {previous_status} -> {target_status}"
        )


class DownloadRunManager:
    """SimulationCase 下的一次数据下载任务 CRUD。"""

    @staticmethod
    def _validate_download_run_id(download_run_id: str) -> None:
        if not _DOWNLOAD_RUN_ID_PATTERN.fullmatch(download_run_id):
            raise ValueError(
                "download_run_id 必须以字母或数字开头，只能包含字母、数字、"
                "下划线、短横线和点，长度不超过 128 个字符。"
            )

    @classmethod
    def _validate_lifecycle_values(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        lifecycle_status: str,
        output_artifact_ids: list[str],
        external_ref_ids: list[str],
    ) -> None:
        """校验下载状态及其产物、外部任务引用。"""
        if lifecycle_status not in DOWNLOAD_RUN_LIFECYCLE_STATUSES:
            raise ValueError(f"不支持的 DownloadRun 状态: {lifecycle_status}")
        for field_name, values in (
            ("output_artifact_ids", output_artifact_ids),
            ("external_ref_ids", external_ref_ids),
        ):
            if not isinstance(values, list) or any(
                not isinstance(value, str) or not value.strip() for value in values
            ):
                raise ValueError(f"{field_name} 必须是非空字符串组成的数组。")
        for artifact_id in output_artifact_ids:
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
            "download_runs",
        )

    @staticmethod
    def _run_path(
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        download_run_id: str,
    ) -> tuple[str, ...]:
        return (
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
            simulation_case_id,
            "download_runs",
            f"{download_run_id}.json",
        )

    @classmethod
    def _ensure_refs_exist(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        workflow_step_id: str | None = None,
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
        if workflow_step_id is not None:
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
    def create_download_run(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        download_run_id: str,
        metadata: dict[str, Any] | None = None,
        *,
        workflow_step_id: str | None = None,
        source_type: str = "",
        source: dict[str, Any] | None = None,
        description: str = "",
        lifecycle_status: str = "pending",
        output_artifact_ids: list[str] | None = None,
        external_ref_ids: list[str] | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
    ) -> DownloadRun:
        """创建新 DownloadRun。如果已存在，加载并返回已有记录。"""
        cls._validate_download_run_id(download_run_id)
        cls._ensure_refs_exist(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
        )
        existing = cls.get_download_run(
            project_id,
            conversation_id,
            simulation_case_id,
            download_run_id,
        )
        if existing:
            return existing

        for field_name, values in (
            ("output_artifact_ids", output_artifact_ids or []),
            ("external_ref_ids", external_ref_ids or []),
        ):
            if not isinstance(values, list):
                raise ValueError(f"{field_name} 必须是数组。")
        resolved_output_artifact_ids = list(dict.fromkeys(output_artifact_ids or []))
        resolved_external_ref_ids = list(dict.fromkeys(external_ref_ids or []))
        cls._validate_lifecycle_values(
            project_id,
            conversation_id,
            simulation_case_id,
            lifecycle_status,
            resolved_output_artifact_ids,
            resolved_external_ref_ids,
        )

        download_run = DownloadRun(
            download_run_id=download_run_id,
            project_id=project_id,
            conversation_id=conversation_id,
            simulation_case_id=simulation_case_id,
            workflow_step_id=workflow_step_id,
            source_type=source_type,
            source=source or {},
            description=description,
            lifecycle_status=lifecycle_status,
            output_artifact_ids=resolved_output_artifact_ids,
            external_ref_ids=resolved_external_ref_ids,
            metadata=metadata or {},
            started_at=started_at,
            completed_at=completed_at,
        )
        StateManager.save_json(
            download_run.to_dict(),
            *cls._run_path(
                project_id,
                conversation_id,
                simulation_case_id,
                download_run_id,
            ),
        )
        log_lifecycle_created(
            "DownloadRun",
            download_run_id,
            lifecycle_status,
            source_type=source_type,
            workflow_step_id=workflow_step_id,
        )
        return download_run

    @classmethod
    def get_download_run(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        download_run_id: str,
    ) -> DownloadRun | None:
        """按 ID 获取 DownloadRun。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        SimulationCaseManager._validate_simulation_case_id(simulation_case_id)
        cls._validate_download_run_id(download_run_id)
        data = StateManager.load_json(
            *cls._run_path(
                project_id,
                conversation_id,
                simulation_case_id,
                download_run_id,
            )
        )
        if data is None:
            return None
        if not isinstance(data, dict):
            raise ValueError("download_run 文件必须是对象。")
        return DownloadRun.from_dict(data)

    @classmethod
    def list_download_runs(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
    ) -> list[str]:
        """列出 SimulationCase 下所有 DownloadRun ID。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        SimulationCaseManager._validate_simulation_case_id(simulation_case_id)
        download_run_ids: list[str] = []
        for path in cls._run_dir(
            project_id,
            conversation_id,
            simulation_case_id,
        ).glob("*.json"):
            download_run_ids.append(path.stem)
        return sorted(download_run_ids)

    @classmethod
    def update_download_run(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        download_run_id: str,
        updates: dict[str, Any],
    ) -> DownloadRun | None:
        """更新 DownloadRun 记录。"""
        download_run = cls.get_download_run(
            project_id,
            conversation_id,
            simulation_case_id,
            download_run_id,
        )
        if download_run is None:
            return None

        previous_status = download_run.lifecycle_status
        target_status = updates.get("lifecycle_status", previous_status)
        raw_output_artifact_ids = updates.get(
            "output_artifact_ids", download_run.output_artifact_ids
        )
        raw_external_ref_ids = updates.get(
            "external_ref_ids", download_run.external_ref_ids
        )
        if not isinstance(raw_output_artifact_ids, list):
            raise ValueError("output_artifact_ids 必须是数组。")
        if not isinstance(raw_external_ref_ids, list):
            raise ValueError("external_ref_ids 必须是数组。")
        output_artifact_ids = list(dict.fromkeys(raw_output_artifact_ids))
        external_ref_ids = list(dict.fromkeys(raw_external_ref_ids))
        validate_download_run_transition(previous_status, target_status)
        cls._validate_lifecycle_values(
            project_id,
            conversation_id,
            simulation_case_id,
            target_status,
            output_artifact_ids,
            external_ref_ids,
        )
        updates = {
            **updates,
            "output_artifact_ids": output_artifact_ids,
            "external_ref_ids": external_ref_ids,
        }
        for field_name in (
            "workflow_step_id",
            "source_type",
            "source",
            "description",
            "lifecycle_status",
            "output_artifact_ids",
            "external_ref_ids",
            "started_at",
            "completed_at",
        ):
            if field_name in updates:
                setattr(download_run, field_name, updates[field_name])
        if "metadata" in updates:
            download_run.metadata.update(updates["metadata"])

        cls._ensure_refs_exist(
            project_id,
            conversation_id,
            simulation_case_id,
            download_run.workflow_step_id,
        )
        download_run.updated_at = datetime.now().isoformat()
        StateManager.save_json(
            download_run.to_dict(),
            *cls._run_path(
                project_id,
                conversation_id,
                simulation_case_id,
                download_run_id,
            ),
        )
        log_lifecycle_transition(
            "DownloadRun",
            download_run_id,
            previous_status,
            download_run.lifecycle_status,
        )
        return download_run

    @classmethod
    def complete_download_run(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        download_run_id: str,
        *,
        output_artifact_ids: list[str] | None = None,
    ) -> DownloadRun | None:
        """将 DownloadRun 标记为 completed。"""
        updates: dict[str, Any] = {
            "lifecycle_status": "completed",
            "completed_at": datetime.now().isoformat(),
        }
        if output_artifact_ids is not None:
            updates["output_artifact_ids"] = output_artifact_ids
        return cls.update_download_run(
            project_id,
            conversation_id,
            simulation_case_id,
            download_run_id,
            updates,
        )

    @classmethod
    def fail_download_run(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        download_run_id: str,
    ) -> DownloadRun | None:
        """将 DownloadRun 标记为 failed。"""
        return cls.update_download_run(
            project_id,
            conversation_id,
            simulation_case_id,
            download_run_id,
            {
                "lifecycle_status": "failed",
                "completed_at": datetime.now().isoformat(),
            },
        )
