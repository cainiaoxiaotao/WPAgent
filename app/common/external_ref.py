"""ExternalRefManager — 外部系统对象引用管理。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any

from app.common.conversation import ConversationManager
from app.common.models import ExternalRef
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager


_EXTERNAL_REF_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


class ExternalRefManager:
    """SimulationCase 下的外部系统对象引用 CRUD。"""

    @staticmethod
    def _validate_external_ref_id(external_ref_id: str) -> None:
        if not _EXTERNAL_REF_ID_PATTERN.fullmatch(external_ref_id):
            raise ValueError(
                "external_ref_id 必须以字母或数字开头，只能包含字母、数字、"
                "下划线、短横线和点，长度不超过 128 个字符。"
            )

    @staticmethod
    def _validate_values(
        ref_type: str,
        provider: str,
        external_id: str | None,
        uri: str | None,
    ) -> None:
        """保证 ExternalRef 足以重新定位外部对象。"""
        if not isinstance(ref_type, str) or not ref_type.strip():
            raise ValueError("ExternalRef.ref_type 不能为空。")
        if not isinstance(provider, str) or not provider.strip():
            raise ValueError("ExternalRef.provider 不能为空。")
        if not any(isinstance(value, str) and value.strip() for value in (external_id, uri)):
            raise ValueError("ExternalRef 至少需要 external_id 或 uri。")

    @staticmethod
    def _ref_dir(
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
            "external_refs",
        )

    @staticmethod
    def _ref_path(
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        external_ref_id: str,
    ) -> tuple[str, ...]:
        return (
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
            simulation_case_id,
            "external_refs",
            f"{external_ref_id}.json",
        )

    @classmethod
    def _ensure_refs_exist(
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
    def create_external_ref(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        external_ref_id: str,
        metadata: dict[str, Any] | None = None,
        *,
        ref_type: str = "",
        provider: str = "",
        external_id: str | None = None,
        uri: str | None = None,
        description: str = "",
    ) -> ExternalRef:
        """创建新 ExternalRef。如果已存在，加载并返回已有引用。"""
        cls._validate_external_ref_id(external_ref_id)
        cls._ensure_refs_exist(project_id, conversation_id, simulation_case_id)
        cls._validate_values(ref_type, provider, external_id, uri)
        existing = cls.get_external_ref(
            project_id,
            conversation_id,
            simulation_case_id,
            external_ref_id,
        )
        if existing:
            return existing

        external_ref = ExternalRef(
            external_ref_id=external_ref_id,
            project_id=project_id,
            conversation_id=conversation_id,
            simulation_case_id=simulation_case_id,
            ref_type=ref_type,
            provider=provider,
            external_id=external_id,
            uri=uri,
            description=description,
            metadata=metadata or {},
        )
        StateManager.save_json(
            external_ref.to_dict(),
            *cls._ref_path(
                project_id,
                conversation_id,
                simulation_case_id,
                external_ref_id,
            ),
        )
        return external_ref

    @classmethod
    def get_external_ref(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        external_ref_id: str,
    ) -> ExternalRef | None:
        """按 ID 获取 ExternalRef。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        SimulationCaseManager._validate_simulation_case_id(simulation_case_id)
        cls._validate_external_ref_id(external_ref_id)
        data = StateManager.load_json(
            *cls._ref_path(
                project_id,
                conversation_id,
                simulation_case_id,
                external_ref_id,
            )
        )
        if data is None:
            return None
        if not isinstance(data, dict):
            raise ValueError("external_ref 文件必须是对象。")
        return ExternalRef.from_dict(data)

    @classmethod
    def list_external_refs(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
    ) -> list[str]:
        """列出 SimulationCase 下所有 ExternalRef ID。"""
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        SimulationCaseManager._validate_simulation_case_id(simulation_case_id)
        external_ref_ids: list[str] = []
        for path in cls._ref_dir(
            project_id,
            conversation_id,
            simulation_case_id,
        ).glob("*.json"):
            external_ref_ids.append(path.stem)
        return sorted(external_ref_ids)

    @classmethod
    def update_external_ref(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        external_ref_id: str,
        updates: dict[str, Any],
    ) -> ExternalRef | None:
        """更新 ExternalRef 信息。"""
        external_ref = cls.get_external_ref(
            project_id,
            conversation_id,
            simulation_case_id,
            external_ref_id,
        )
        if external_ref is None:
            return None

        for field_name in (
            "ref_type",
            "provider",
            "external_id",
            "uri",
            "description",
        ):
            if field_name in updates:
                setattr(external_ref, field_name, updates[field_name])
        if "metadata" in updates:
            external_ref.metadata.update(updates["metadata"])

        cls._validate_values(
            external_ref.ref_type,
            external_ref.provider,
            external_ref.external_id,
            external_ref.uri,
        )

        cls._ensure_refs_exist(project_id, conversation_id, simulation_case_id)
        external_ref.updated_at = datetime.now().isoformat()
        StateManager.save_json(
            external_ref.to_dict(),
            *cls._ref_path(
                project_id,
                conversation_id,
                simulation_case_id,
                external_ref_id,
            ),
        )
        return external_ref
