"""ConfigVersionManager — 配置版本快照管理。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any

from app.common.artifact import ArtifactManager
from app.common.conversation import ConversationManager
from app.common.log_events import log_lifecycle_created, log_lifecycle_transition
from app.common.models import ConfigVersion
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager


_CONFIG_VERSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
CONFIG_VERSION_TYPES = frozenset({
    "wps_namelist",
    "wrf_namelist",
    "palmpy_config",
    "wrf4palm_config",
    "palm_namelist",
})
CONFIG_VERSION_LIFECYCLE_STATUSES = frozenset({
    "draft",
    "validating",
    "validated",
    "active",
    "rejected",
    "superseded",
})
CONFIG_VERSION_ALLOWED_TRANSITIONS = {
    "draft": frozenset({"validating"}),
    "validating": frozenset({"validated", "rejected"}),
    "validated": frozenset({"validating", "active"}),
    "active": frozenset({"superseded"}),
    "rejected": frozenset({"validating"}),
    "superseded": frozenset(),
}
_CONFIG_ARTIFACT_TYPE_BY_CONFIG_TYPE = {
    "wps_namelist": "wps_namelist",
    "wrf_namelist": "wrf_namelist",
    "palmpy_config": "palmpy_config",
    "wrf4palm_config": "wrf4palm_config",
    "palm_namelist": "palm_namelist",
}


class ConfigVersionManager:
    """WorkflowStep 下的配置版本快照 CRUD。"""

    @staticmethod
    def _validate_config_version_id(config_version_id: str) -> None:
        if not _CONFIG_VERSION_ID_PATTERN.fullmatch(config_version_id):
            raise ValueError(
                "config_version_id 必须以字母或数字开头，只能包含字母、数字、"
                "下划线、短横线和点，长度不超过 128 个字符。"
            )

    @staticmethod
    def _validate_config_type(config_type: str) -> None:
        """校验 ConfigVersion 表示的配置文件类型。"""
        if config_type not in CONFIG_VERSION_TYPES:
            supported = "、".join(sorted(CONFIG_VERSION_TYPES))
            raise ValueError(f"不支持的 config_type: {config_type}；可选值: {supported}")

    @staticmethod
    def _validate_lifecycle_status(lifecycle_status: str) -> None:
        """校验 ConfigVersion 生命周期状态。"""
        if lifecycle_status not in CONFIG_VERSION_LIFECYCLE_STATUSES:
            raise ValueError(f"不支持的 ConfigVersion 状态: {lifecycle_status}")

    @staticmethod
    def _validate_status_transition(previous_status: str, target_status: str) -> None:
        """拒绝破坏配置版本语义的状态转换。"""
        if previous_status == target_status:
            return
        allowed_targets = CONFIG_VERSION_ALLOWED_TRANSITIONS.get(previous_status)
        if allowed_targets is None or target_status not in allowed_targets:
            raise ValueError(
                "不允许的 ConfigVersion 状态转换: "
                f"{previous_status} -> {target_status}"
            )

    @classmethod
    def _validate_artifact_ids(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        artifact_ids: list[str],
        field_name: str,
        *,
        required: bool,
    ) -> None:
        """校验关联 Artifact 已存在且属于同一 SimulationCase。"""
        if not isinstance(artifact_ids, list) or any(
            not isinstance(item, str) or not item.strip() for item in artifact_ids
        ):
            raise ValueError(f"{field_name} 必须是非空字符串组成的数组。")
        if required and not artifact_ids:
            raise ValueError(f"{field_name} 至少需要一个 Artifact ID。")
        if len(set(artifact_ids)) != len(artifact_ids):
            raise ValueError(f"{field_name} 不能包含重复的 Artifact ID。")
        for artifact_id in artifact_ids:
            artifact = ArtifactManager.get_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                artifact_id,
            )
            if artifact is None:
                raise ValueError(f"{field_name} 引用了不存在的 Artifact: {artifact_id}")

    @staticmethod
    def _config_dir(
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
            "config_versions",
        )

    @staticmethod
    def _config_path(
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        config_version_id: str,
    ) -> tuple[str, ...]:
        return (
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
            simulation_case_id,
            "config_versions",
            f"{config_version_id}.json",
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
    def create_config_version(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        workflow_step_id: str,
        config_version_id: str,
        metadata: dict[str, Any] | None = None,
        *,
        config_type: str,
        name: str | None = None,
        description: str = "",
        parent_config_version_id: str | None = None,
        lifecycle_status: str = "draft",
        config_artifact_ids: list[str] | None = None,
        validation_artifact_ids: list[str] | None = None,
    ) -> ConfigVersion:
        """创建新的配置版本，拒绝重复 ID 指向不同配置文件。"""
        cls._ensure_parent_exists(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
        )
        cls._validate_config_version_id(config_version_id)
        cls._validate_config_type(config_type)
        cls._validate_lifecycle_status(lifecycle_status)
        if lifecycle_status != "draft":
            raise ValueError("新建 ConfigVersion 的 lifecycle_status 必须是 draft。")
        if validation_artifact_ids:
            raise ValueError("新建 ConfigVersion 时不能包含 validation_artifact_ids。")
        resolved_config_artifact_ids = config_artifact_ids or []
        cls._validate_artifact_ids(
            project_id,
            conversation_id,
            simulation_case_id,
            resolved_config_artifact_ids,
            "config_artifact_ids",
            required=True,
        )
        expected_artifact_type = _CONFIG_ARTIFACT_TYPE_BY_CONFIG_TYPE[config_type]
        for artifact_id in resolved_config_artifact_ids:
            artifact = ArtifactManager.get_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                artifact_id,
            )
            if artifact is None or artifact.artifact_type != expected_artifact_type:
                raise ValueError(
                    f"{config_type} 只能关联 artifact_type 为 "
                    f"{expected_artifact_type} 的配置 Artifact。"
                )
        if parent_config_version_id is not None:
            cls._validate_config_version_id(parent_config_version_id)
            parent = cls.get_config_version(
                project_id,
                conversation_id,
                simulation_case_id,
                parent_config_version_id,
            )
            if parent is None:
                raise ValueError(
                    f"parent_config_version_id 不存在: {parent_config_version_id}"
                )
            if parent.config_type != config_type:
                raise ValueError("子版本与父版本的 config_type 必须一致。")

        existing = cls.get_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
        )
        if existing:
            raise ValueError(f"config_version_id 已存在: {config_version_id}")

        config_version = ConfigVersion(
            config_version_id=config_version_id,
            project_id=project_id,
            conversation_id=conversation_id,
            simulation_case_id=simulation_case_id,
            workflow_step_id=workflow_step_id,
            config_type=config_type,
            name=name or config_version_id,
            description=description,
            parent_config_version_id=parent_config_version_id,
            lifecycle_status=lifecycle_status,
            config_artifact_ids=resolved_config_artifact_ids,
            validation_artifact_ids=[],
            metadata=metadata or {},
        )
        StateManager.save_json(
            config_version.to_dict(),
            *cls._config_path(
                project_id,
                conversation_id,
                simulation_case_id,
                config_version_id,
            ),
        )
        log_lifecycle_created(
            "ConfigVersion",
            config_version_id,
            lifecycle_status,
            workflow_step_id=workflow_step_id,
        )
        return config_version

    @classmethod
    def get_config_version(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        config_version_id: str,
    ) -> ConfigVersion | None:
        """按 ID 获取配置版本。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        SimulationCaseManager._validate_simulation_case_id(simulation_case_id)
        cls._validate_config_version_id(config_version_id)
        data = StateManager.load_json(
            *cls._config_path(
                project_id,
                conversation_id,
                simulation_case_id,
                config_version_id,
            )
        )
        if data is None:
            return None
        return ConfigVersion.from_dict(data)

    @classmethod
    def list_config_versions(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
    ) -> list[str]:
        """列出 SimulationCase 下所有配置版本 ID。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        SimulationCaseManager._validate_simulation_case_id(simulation_case_id)
        config_version_ids: list[str] = []
        for path in cls._config_dir(
            project_id,
            conversation_id,
            simulation_case_id,
        ).glob("*.json"):
            config_version_ids.append(path.stem)
        return sorted(config_version_ids)

    @classmethod
    def update_config_version(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        config_version_id: str,
        updates: dict[str, Any],
    ) -> ConfigVersion | None:
        """受控更新配置版本的描述、校验 Artifact 和生命周期状态。"""
        config_version = cls.get_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
        )
        if config_version is None:
            return None
        immutable_fields = {
            "workflow_step_id",
            "config_type",
            "parent_config_version_id",
            "config_artifact_ids",
            "metadata",
        }
        forbidden_fields = sorted(set(updates) & immutable_fields)
        if forbidden_fields:
            fields = "、".join(forbidden_fields)
            raise ValueError(f"ConfigVersion 不允许修改不可变字段: {fields}")

        previous_status = config_version.lifecycle_status
        target_status = updates.get("lifecycle_status", previous_status)
        cls._validate_lifecycle_status(target_status)
        cls._validate_status_transition(previous_status, target_status)

        if "validation_artifact_ids" in updates:
            validation_artifact_ids = updates["validation_artifact_ids"]
            cls._validate_artifact_ids(
                project_id,
                conversation_id,
                simulation_case_id,
                validation_artifact_ids,
                "validation_artifact_ids",
                required=False,
            )
            previous_ids = config_version.validation_artifact_ids
            if validation_artifact_ids[:len(previous_ids)] != previous_ids:
                raise ValueError("validation_artifact_ids 只能追加，不能覆盖或删除历史校验。")

        for field_name in ("name", "description", "lifecycle_status", "validation_artifact_ids"):
            if field_name in updates:
                setattr(config_version, field_name, updates[field_name])
        cls._ensure_parent_exists(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version.workflow_step_id,
        )
        config_version.updated_at = datetime.now().isoformat()
        StateManager.save_json(
            config_version.to_dict(),
            *cls._config_path(
                project_id,
                conversation_id,
                simulation_case_id,
                config_version_id,
            ),
        )
        log_lifecycle_transition(
            "ConfigVersion",
            config_version_id,
            previous_status,
            config_version.lifecycle_status,
        )
        return config_version

    @classmethod
    def begin_validation(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        config_version_id: str,
    ) -> ConfigVersion | None:
        """把草稿或待复核版本切换为 validating。"""
        return cls.update_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
            {"lifecycle_status": "validating"},
        )

    @classmethod
    def record_validation_result(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        config_version_id: str,
        validation_artifact_id: str,
        *,
        passed: bool,
    ) -> ConfigVersion | None:
        """追加一次校验 Artifact，并根据结果切换为 validated 或 rejected。"""
        config_version = cls.get_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
        )
        if config_version is None:
            return None
        validation_artifact_ids = [
            *config_version.validation_artifact_ids,
            validation_artifact_id,
        ]
        return cls.update_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
            {
                "validation_artifact_ids": validation_artifact_ids,
                "lifecycle_status": "validated" if passed else "rejected",
            },
        )

    @classmethod
    def activate_config_version(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        config_version_id: str,
    ) -> ConfigVersion | None:
        """激活一个已校验版本，并淘汰同类型的旧 active 版本。"""
        target = cls.get_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
        )
        if target is None:
            return None
        if target.lifecycle_status != "validated":
            raise ValueError("只有 validated 的 ConfigVersion 可以激活。")

        for existing_id in cls.list_config_versions(
            project_id,
            conversation_id,
            simulation_case_id,
        ):
            existing = cls.get_config_version(
                project_id,
                conversation_id,
                simulation_case_id,
                existing_id,
            )
            if (
                existing is None
                or existing.config_version_id == target.config_version_id
                or existing.config_type != target.config_type
                or existing.lifecycle_status != "active"
            ):
                continue
            cls.update_config_version(
                project_id,
                conversation_id,
                simulation_case_id,
                existing.config_version_id,
                {"lifecycle_status": "superseded"},
            )

        return cls.update_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
            {"lifecycle_status": "active"},
        )
