"""Project, Conversation, and Message business service."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.common.agent_run import AgentRunManager
from app.common.conversation import ConversationManager
from app.common.message import MessageManager
from app.common.project import ProjectManager


_ACTIVE_AGENT_RUN_STATUSES = frozenset({"queued", "running", "cancelling"})


class ConversationBusyError(RuntimeError):
    """Conversation 仍有后台运行时拒绝删除。"""


# 生成当天日期字符串，用于默认 Project 和 Conversation 标题。
def _today() -> str:
    return datetime.now().strftime("%Y%m%d")


# 将可能不是 dict 的 metadata 清洗成可合并的字典。
def _metadata(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


# 列出所有 Project，并返回可直接序列化的字典列表。
def list_projects() -> list[dict[str, Any]]:
    projects: list[dict[str, Any]] = []
    for project_id in ProjectManager.list_projects():
        project = ProjectManager.get_project(project_id)
        if project is not None:
            projects.append(project.to_dict())
    return projects


# 创建或获取一个 Project。
def create_project(body: dict[str, Any]) -> dict[str, Any]:
    project_id = str(body.get("project_id", "")).strip()
    if not project_id:
        raise ValueError("project_id 不能为空")
    project = ProjectManager.create_project(
        project_id,
        name=body.get("name") or f"Project {_today()}",
        description=str(body.get("description", "")),
        metadata=_metadata(body.get("metadata")),
    )
    return project.to_dict()


# 读取指定 Project。
def get_project(project_id: str) -> dict[str, Any]:
    project = ProjectManager.get_project(project_id)
    if project is None:
        raise KeyError(project_id)
    return project.to_dict()


# 更新 Project 元数据。
def update_project(project_id: str, updates: dict[str, Any]) -> dict[str, Any]:
    project = ProjectManager.update_project(project_id, updates)
    if project is None:
        raise KeyError(project_id)
    return project.to_dict()


# 列出 Project 下的所有 Conversation。
def list_conversations(project_id: str) -> list[dict[str, Any]]:
    if ProjectManager.get_project(project_id) is None:
        raise KeyError(project_id)
    conversations: list[dict[str, Any]] = []
    for conversation_id in ConversationManager.list_conversations(project_id):
        conversation = ConversationManager.get_conversation(project_id, conversation_id)
        if conversation is not None:
            conversations.append(conversation.to_dict())
    return conversations


# 创建或获取一个 Conversation；如果 Project 不存在，则先创建 Project。
def create_conversation(project_id: str, body: dict[str, Any]) -> dict[str, Any]:
    conversation_id = str(body.get("conversation_id", "")).strip()
    if not conversation_id:
        raise ValueError("conversation_id 不能为空")
    if ProjectManager.get_project(project_id) is None:
        ProjectManager.create_project(project_id, name=f"Project {_today()}")
    conversation = ConversationManager.create_conversation(
        project_id,
        conversation_id,
        title=body.get("title") or f"Conversation {_today()}",
        summary=str(body.get("summary", "")),
        metadata=_metadata(body.get("metadata")),
    )
    return conversation.to_dict()


# 读取指定 Conversation。
def get_conversation(project_id: str, conversation_id: str) -> dict[str, Any]:
    conversation = ConversationManager.get_conversation(project_id, conversation_id)
    if conversation is None:
        raise KeyError(conversation_id)
    return conversation.to_dict()


# 更新 Conversation 元数据。
def update_conversation(
    project_id: str,
    conversation_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    conversation = ConversationManager.update_conversation(
        project_id,
        conversation_id,
        updates,
    )
    if conversation is None:
        raise KeyError(conversation_id)
    return conversation.to_dict()


# 永久删除 Conversation；运行中的 AgentRun 必须先完成或取消。
def delete_conversation(project_id: str, conversation_id: str) -> None:
    if ConversationManager.get_conversation(project_id, conversation_id) is None:
        raise KeyError(conversation_id)

    active_agent_run_ids: list[str] = []
    for agent_run_id in AgentRunManager.list_agent_runs(
        project_id,
        conversation_id,
    ):
        agent_run = AgentRunManager.get_agent_run(
            project_id,
            conversation_id,
            agent_run_id,
        )
        if (
            agent_run is not None
            and agent_run.lifecycle_status in _ACTIVE_AGENT_RUN_STATUSES
        ):
            active_agent_run_ids.append(agent_run_id)

    if active_agent_run_ids:
        raise ConversationBusyError(
            "Conversation 中仍有运行中的 AgentRun，请先等待完成或取消："
            + ", ".join(active_agent_run_ids)
        )
    if not ConversationManager.delete_conversation(project_id, conversation_id):
        raise KeyError(conversation_id)


# 读取 Conversation 下的所有消息。
def list_messages(project_id: str, conversation_id: str) -> list[dict[str, Any]]:
    messages = MessageManager.list_messages(project_id, conversation_id)
    return [message.to_dict() for message in messages]


# 向 Conversation 追加一条消息。
def append_message(
    project_id: str,
    conversation_id: str,
    body: dict[str, Any],
) -> dict[str, Any]:
    from agent.records.conversation_records import append_message as _append_message

    role = str(body.get("role", "")).strip()
    content = str(body.get("content", "")).strip()
    if not role:
        raise ValueError("role 不能为空")
    if not content:
        raise ValueError("content 不能为空")
    message = _append_message(
        project_id,
        conversation_id,
        role,
        content,
        metadata=_metadata(body.get("metadata")),
    )
    return message.to_dict()
