"""MessageManager — Conversation 消息管理。"""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any

from app.common.agent_run import AgentRunManager
from app.common.conversation import ConversationManager
from app.common.models import Message
from app.common.project import ProjectManager
from app.common.state import StateManager


_MESSAGE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


class MessageManager:
    """Conversation 下的 messages.json 读写管理。"""

    @staticmethod
    def _validate_message_id(message_id: str) -> None:
        if not _MESSAGE_ID_PATTERN.fullmatch(message_id):
            raise ValueError(
                "message_id 必须以字母或数字开头，只能包含字母、数字、"
                "下划线、短横线和点，长度不超过 128 个字符。"
            )

    @staticmethod
    def _messages_path(project_id: str, conversation_id: str) -> tuple[str, ...]:
        return (
            project_id,
            "conversations",
            conversation_id,
            "messages.json",
        )

    @classmethod
    def _ensure_refs_exist(
        cls,
        project_id: str,
        conversation_id: str,
        agent_run_id: str | None = None,
    ) -> None:
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        if ProjectManager.get_project(project_id) is None:
            raise ValueError(f"project_id 不存在: {project_id}")
        if ConversationManager.get_conversation(project_id, conversation_id) is None:
            raise ValueError(f"conversation_id 不存在: {conversation_id}")
        if agent_run_id is not None:
            AgentRunManager._validate_agent_run_id(agent_run_id)
            if AgentRunManager.get_agent_run(
                project_id,
                conversation_id,
                agent_run_id,
            ) is None:
                raise ValueError(f"agent_run_id 不存在: {agent_run_id}")

    @classmethod
    def _load_messages(
        cls,
        project_id: str,
        conversation_id: str,
    ) -> list[Message]:
        data = StateManager.load_json(*cls._messages_path(project_id, conversation_id))
        if data is None:
            return []
        if not isinstance(data, list):
            raise ValueError("messages.json 必须是数组。")
        return [Message.from_dict(item) for item in data]

    @classmethod
    def _save_messages(
        cls,
        project_id: str,
        conversation_id: str,
        messages: list[Message],
    ) -> None:
        StateManager.save_json(
            [message.to_dict() for message in messages],
            *cls._messages_path(project_id, conversation_id),
        )

    @classmethod
    def append_message(
        cls,
        project_id: str,
        conversation_id: str,
        message_id: str,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
        *,
        agent_run_id: str | None = None,
    ) -> Message:
        """向 Conversation 追加一条消息。"""
        cls._validate_message_id(message_id)
        cls._ensure_refs_exist(project_id, conversation_id, agent_run_id)
        if cls.get_message(project_id, conversation_id, message_id) is not None:
            raise ValueError(f"message_id 已存在: {message_id}")

        message = Message(
            content=content,
            message_id=message_id,
            project_id=project_id,
            conversation_id=conversation_id,
            role=role,
            agent_run_id=agent_run_id,
            metadata=metadata or {},
        )
        messages = cls._load_messages(project_id, conversation_id)
        messages.append(message)
        cls._save_messages(project_id, conversation_id, messages)
        return message

    @classmethod
    def get_message(
        cls,
        project_id: str,
        conversation_id: str,
        message_id: str,
    ) -> Message | None:
        """按 ID 获取消息。"""
        cls._validate_message_id(message_id)
        cls._ensure_refs_exist(project_id, conversation_id)
        for message in cls._load_messages(project_id, conversation_id):
            if message.message_id == message_id:
                return message
        return None

    @classmethod
    def list_messages(
        cls,
        project_id: str,
        conversation_id: str,
        role: str | None = None,
    ) -> list[Message]:
        """按保存顺序列出 Conversation 下的消息，可按 role 过滤。"""
        cls._ensure_refs_exist(project_id, conversation_id)
        messages = cls._load_messages(project_id, conversation_id)
        if role is None:
            return messages
        return [message for message in messages if message.role == role]

    @classmethod
    def update_message(
        cls,
        project_id: str,
        conversation_id: str,
        message_id: str,
        updates: dict[str, Any],
    ) -> Message | None:
        """更新消息内容或关联信息。"""
        cls._validate_message_id(message_id)
        messages = cls._load_messages(project_id, conversation_id)
        target: Message | None = None
        for message in messages:
            if message.message_id == message_id:
                target = message
                break
        if target is None:
            return None

        for field_name in ("content", "role", "agent_run_id"):
            if field_name in updates:
                setattr(target, field_name, updates[field_name])
        if "metadata" in updates:
            target.metadata.update(updates["metadata"])

        cls._ensure_refs_exist(project_id, conversation_id, target.agent_run_id)
        target.updated_at = datetime.now().isoformat()
        cls._save_messages(project_id, conversation_id, messages)
        return target
