"""ConversationManager — 对话线程管理。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any

from app.common.log_events import log_lifecycle_deleted
from app.common.models import Conversation
from app.common.project import ProjectManager
from app.common.state import StateManager


_CONVERSATION_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


class ConversationManager:
    """项目下的对话线程 CRUD。"""

    @staticmethod
    def _validate_conversation_id(conversation_id: str) -> None:
        if not _CONVERSATION_ID_PATTERN.fullmatch(conversation_id):
            raise ValueError(
                "conversation_id 必须以字母或数字开头，只能包含字母、数字、"
                "下划线、短横线和点，长度不超过 128 个字符。"
            )

    @staticmethod
    def _conversation_dir(project_id: str, conversation_id: str) -> Path:
        return StateManager._resolve(project_id, "conversations", conversation_id)

    @staticmethod
    def _conversation_path(
        project_id: str, conversation_id: str
    ) -> tuple[str, ...]:
        return (
            project_id,
            "conversations",
            conversation_id,
            "conversation.json",
        )

    @classmethod
    def create_conversation(
        cls,
        project_id: str,
        conversation_id: str,
        metadata: dict[str, Any] | None = None,
        *,
        title: str | None = None,
        summary: str = "",
        active_simulation_case_id: str | None = None,
        make_active: bool = True,
    ) -> Conversation:
        """创建新对话。如果已存在，加载并返回已有对话。"""
        ProjectManager._validate_project_id(project_id)
        cls._validate_conversation_id(conversation_id)
        if ProjectManager.get_project(project_id) is None:
            raise ValueError(f"project_id 不存在: {project_id}")

        existing = cls.get_conversation(project_id, conversation_id)
        if existing:
            if make_active:
                ProjectManager.update_project(
                    project_id,
                    {"active_conversation_id": conversation_id},
                )
            return existing

        conversation = Conversation(
            conversation_id=conversation_id,
            project_id=project_id,
            title=title or conversation_id,
            summary=summary,
            active_simulation_case_id=active_simulation_case_id,
            metadata=metadata or {},
        )
        StateManager.save_json(
            conversation.to_dict(),
            *cls._conversation_path(project_id, conversation_id),
        )
        if make_active:
            ProjectManager.update_project(
                project_id,
                {"active_conversation_id": conversation_id},
            )
        return conversation

    @classmethod
    def get_conversation(
        cls, project_id: str, conversation_id: str
    ) -> Conversation | None:
        """按项目 ID 和对话 ID 获取对话。"""
        ProjectManager._validate_project_id(project_id)
        cls._validate_conversation_id(conversation_id)
        data = StateManager.load_json(
            *cls._conversation_path(project_id, conversation_id)
        )
        if data is None:
            return None
        return Conversation.from_dict(data)

    @classmethod
    def list_conversations(cls, project_id: str) -> list[str]:
        """列出项目下所有对话 ID。"""
        ProjectManager._validate_project_id(project_id)
        conversation_ids: list[str] = []
        for conversation_id in StateManager.list_subdirs(
            project_id,
            "conversations",
        ):
            if StateManager.exists(
                project_id,
                "conversations",
                conversation_id,
                "conversation.json",
            ):
                conversation_ids.append(conversation_id)
        return conversation_ids

    @classmethod
    def get_conversation_root(
        cls, project_id: str, conversation_id: str
    ) -> Path:
        """获取对话根目录。"""
        ProjectManager._validate_project_id(project_id)
        cls._validate_conversation_id(conversation_id)
        return cls._conversation_dir(project_id, conversation_id)

    @classmethod
    def update_conversation(
        cls,
        project_id: str,
        conversation_id: str,
        updates: dict[str, Any],
    ) -> Conversation | None:
        """更新对话线程信息。"""
        conversation = cls.get_conversation(project_id, conversation_id)
        if conversation is None:
            return None
        for field_name in (
            "title",
            "summary",
            "active_simulation_case_id",
        ):
            if field_name in updates:
                setattr(conversation, field_name, updates[field_name])
        if "metadata" in updates:
            conversation.metadata.update(updates["metadata"])
        conversation.updated_at = datetime.now().isoformat()
        StateManager.save_json(
            conversation.to_dict(),
            *cls._conversation_path(project_id, conversation_id),
        )
        return conversation

    @classmethod
    def delete_conversation(
        cls,
        project_id: str,
        conversation_id: str,
    ) -> bool:
        """永久删除对话目录及其中的消息、运行记录和模拟案例。"""
        ProjectManager._validate_project_id(project_id)
        cls._validate_conversation_id(conversation_id)
        if cls.get_conversation(project_id, conversation_id) is None:
            return False

        deleted = StateManager.delete_tree(
            project_id,
            "conversations",
            conversation_id,
        )
        if not deleted:
            return False

        project = ProjectManager.get_project(project_id)
        if project is not None and project.active_conversation_id == conversation_id:
            ProjectManager.update_project(
                project_id,
                {"active_conversation_id": None},
            )
        log_lifecycle_deleted(
            "Conversation",
            conversation_id,
            project_id=project_id,
        )
        return True
