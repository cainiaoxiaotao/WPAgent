"""Conversation Message 持久化和 LLM 上下文过滤测试。"""

from __future__ import annotations

from agent.provider.base import Message as ProviderMessage
from agent.records.conversation_records import (
    append_assistant_message,
    append_message,
    append_user_message,
    load_conversation,
    load_conversation_messages,
)
from app.common.conversation import ConversationManager
from app.common.project import ProjectManager
from app.common.state import StateManager


# 创建测试用 Project 与 Conversation。
def _prepare_scope(tmp_path, monkeypatch) -> tuple[str, str]:
    monkeypatch.setattr(StateManager, "_projects_root", tmp_path / "projects")
    ProjectManager.create_project("project_messages")
    ConversationManager.create_conversation(
        "project_messages", "conversation_messages"
    )
    return "project_messages", "conversation_messages"


# 验证只有 user/assistant 消息进入 LLM 上下文，system 消息仍可持久化。
def test_conversation_keeps_clean_llm_visible_messages(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    append_user_message(project_id, conversation_id, " 你好 ")
    append_message(project_id, conversation_id, "system", "内部系统记录")
    append_assistant_message(project_id, conversation_id, "你好，需要什么帮助？")

    assert load_conversation(project_id, conversation_id) == [
        {"role": "user", "content": "你好"},
        {"role": "assistant", "content": "你好，需要什么帮助？"},
    ]
    assert load_conversation_messages(project_id, conversation_id) == [
        ProviderMessage(role="user", content="你好"),
        ProviderMessage(role="assistant", content="你好，需要什么帮助？"),
    ]


# 验证同一轮 user 和 assistant 消息按顺序追加且拥有独立 message_id。
def test_append_turn_messages_have_stable_order(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    user = append_user_message(project_id, conversation_id, "你有哪些 WRF 的知识")
    assistant = append_assistant_message(
        project_id,
        conversation_id,
        "我熟悉 WRF 的 WPS、namelist 和诊断流程。",
    )

    assert user.message_id != assistant.message_id
    assert load_conversation(project_id, conversation_id) == [
        {"role": "user", "content": "你有哪些 WRF 的知识"},
        {
            "role": "assistant",
            "content": "我熟悉 WRF 的 WPS、namelist 和诊断流程。",
        },
    ]
