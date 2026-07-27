"""Conversation Message adapter for LLM-visible history.

This module does not create Project or Conversation. API-layer code must ensure
those lifecycle objects exist before calling these functions.
"""

from __future__ import annotations

from datetime import datetime

from agent.provider.base import Message as ProviderMessage
from app.common.conversation import ConversationManager
from app.common.message import MessageManager
from app.common.models import Message
from app.common.project import ProjectManager


LLM_VISIBLE_ROLES = {"user", "assistant"}
MESSAGE_ROLES = {"user", "assistant", "system"}


# 生成精确到秒的时间字符串，用于符合 lifecycle.md 的 message_id 命名规范。
def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


# 确保文本内容是非空字符串，并去除首尾空白。
def _clean_content(content: str) -> str:
    if not isinstance(content, str) or not content.strip():
        raise ValueError("message content 必须是非空字符串。")
    return content.strip()


# 判断一条 Message 是否应该进入 LLM 上下文。
def _is_llm_visible(message: Message) -> bool:
    return message.role in LLM_VISIBLE_ROLES and bool(message.content.strip())


# 将 Message 转成简单字典，供裁剪和 provider Message 构造使用。
def _to_llm_dict(message: Message) -> dict[str, str]:
    return {
        "role": message.role,
        "content": message.content.strip(),
    }


# 生成一个新的 message_id，格式为 msg_{yyyymmdd_HHMMSS}_{sequence}。
def next_message_id(project_id: str, conversation_id: str) -> str:
    messages = MessageManager.list_messages(project_id, conversation_id)
    return f"msg_{_timestamp()}_{len(messages) + 1:06d}"


# 校验 Project 和 Conversation 已存在；创建逻辑属于 API 层，不属于本适配层。
def ensure_existing_conversation(project_id: str, conversation_id: str) -> None:
    if ProjectManager.get_project(project_id) is None:
        raise ValueError(f"project_id 不存在: {project_id}")
    if ConversationManager.get_conversation(project_id, conversation_id) is None:
        raise ValueError(f"conversation_id 不存在: {conversation_id}")


# 读取 Conversation 下可见于 LLM 的历史消息字典。
def load_conversation(project_id: str, conversation_id: str) -> list[dict[str, str]]:
    ensure_existing_conversation(project_id, conversation_id)
    messages = MessageManager.list_messages(project_id, conversation_id)
    conversation = ConversationManager.get_conversation(project_id, conversation_id)
    compaction_metadata = (
        conversation.metadata.get("context_compaction", {})
        if conversation is not None
        else {}
    )
    covered_message_count = int(
        compaction_metadata.get("covered_message_count", 0) or 0
    )
    if conversation and conversation.summary and covered_message_count > 0:
        messages = messages[covered_message_count:]
    llm_messages = [
        _to_llm_dict(message)
        for message in messages
        if _is_llm_visible(message)
    ]
    return llm_messages


# 读取 Conversation 下可见于 LLM 的历史消息，并转换为 provider Message。
def load_conversation_messages(
    project_id: str,
    conversation_id: str,
) -> list[ProviderMessage]:
    return [
        ProviderMessage(role=item["role"], content=item["content"])
        for item in load_conversation(project_id, conversation_id)
    ]


# 向 Conversation 追加一条消息，并自动生成 message_id。
def append_message(
    project_id: str,
    conversation_id: str,
    role: str,
    content: str,
    *,
    agent_run_id: str | None = None,
    metadata: dict | None = None,
) -> Message:
    if role not in MESSAGE_ROLES:
        raise ValueError(f"不支持的 message role: {role}")
    ensure_existing_conversation(project_id, conversation_id)
    message_id = next_message_id(project_id, conversation_id)
    return MessageManager.append_message(
        project_id,
        conversation_id,
        message_id,
        role,
        _clean_content(content),
        metadata=metadata,
        agent_run_id=agent_run_id,
    )


# 向 Conversation 追加一条 user 消息。
def append_user_message(
    project_id: str,
    conversation_id: str,
    content: str,
    *,
    agent_run_id: str | None = None,
    metadata: dict | None = None,
) -> Message:
    return append_message(
        project_id,
        conversation_id,
        "user",
        content,
        agent_run_id=agent_run_id,
        metadata=metadata,
    )


# 向 Conversation 追加一条 assistant 消息。
def append_assistant_message(
    project_id: str,
    conversation_id: str,
    content: str,
    *,
    agent_run_id: str | None = None,
    metadata: dict | None = None,
) -> Message:
    return append_message(
        project_id,
        conversation_id,
        "assistant",
        content,
        agent_run_id=agent_run_id,
        metadata=metadata,
    )
