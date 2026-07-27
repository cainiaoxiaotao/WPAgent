"""AgentRun business service.

This module owns the steps needed to start a background AgentRun. API route
modules should call these functions instead of assembling runtime callbacks and
message persistence themselves.
"""

from __future__ import annotations

from typing import Any

from agent.api.dependencies import (
    agent_run_manager,
    get_agent,
)
from agent.provider.base import ToolCall
from agent.records.agent_run_records import new_agent_run_id
from app.common.conversation import ConversationManager
from app.common.project import ProjectManager


# 确认 Project 和 Conversation 已存在；不存在时由后台入口创建。
def ensure_agent_run_scope(
    project_id: str,
    conversation_id: str,
    *,
    project_title: str = "",
    conversation_title: str = "",
) -> tuple[str, str]:
    resolved_project_id = project_id.strip()
    resolved_conversation_id = conversation_id.strip()
    ProjectManager.create_project(
        resolved_project_id,
        name=project_title or resolved_project_id,
    )
    ConversationManager.create_conversation(
        resolved_project_id,
        resolved_conversation_id,
        title=conversation_title or resolved_conversation_id,
    )
    return resolved_project_id, resolved_conversation_id


# 把 Runtime 发出的事件转交给 AgentRunExecutionManager。
def build_event_callback(emit):
    # 接收 Runtime 事件，并原样交给外层 emit。
    def callback(event: dict[str, Any]):
        emit(event)

    return callback


# 构造工具确认回调；服务器模式下默认拒绝昂贵操作。
def build_confirm_callback(emit):
    # 当 Runtime 请求确认昂贵工具时，通知前端并返回拒绝。
    def callback(tc: ToolCall) -> bool:
        emit({
            "type": "confirm_required",
            "data": {"tool": tc.name, "input": dict(tc.input) if tc.input else {}},
        })
        return False

    return callback


# 创建供 AgentRunExecutionManager 在线程中执行的 runner。
def build_agent_run_runner(
    user_input: str,
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
):
    agent_instance = get_agent()

    # 后台线程实际执行的函数：读取历史、运行 Agent，并保存本轮消息。
    def runner(emit, register_cancel):
        from agent.output import bind_agent_run_log, unbind_agent_run_log
        from agent.provider.errors import LLMServiceError, user_visible_agent_error
        from agent.records.conversation_records import (
            append_assistant_message,
            append_user_message,
            load_conversation_messages,
        )

        register_cancel(agent_instance.interrupt)
        agent_instance._event_callback = build_event_callback(emit)
        agent_instance._confirm_callback = build_confirm_callback(emit)
        log_token = bind_agent_run_log(
            project_id,
            conversation_id,
            agent_run_id,
            user_input[:1000],
        )
        user_message_saved = False
        try:
            append_user_message(
                project_id,
                conversation_id,
                user_input,
                agent_run_id=agent_run_id,
            )
            user_message_saved = True
            agent_instance._messages = load_conversation_messages(
                project_id,
                conversation_id,
            )
            assistant_text = agent_instance.run(
                user_input,
                project_id=project_id,
                conversation_id=conversation_id,
                agent_run_id=agent_run_id,
                user_message_already_in_context=True,
            )
            append_assistant_message(
                project_id,
                conversation_id,
                assistant_text,
                agent_run_id=agent_run_id,
            )
            if (
                assistant_text.strip() == "【用户中断】"
                or getattr(agent_instance, "is_interrupted", False)
            ):
                emit({"type": "interrupted", "data": {"text": "用户中断"}})
                return {
                    "status": "cancelled",
                    "result_summary": assistant_text[:1000],
                }
            return {
                "status": "completed",
                "result_summary": assistant_text[:1000],
            }
        except Exception as exc:
            failure_text = user_visible_agent_error(exc)
            if not user_message_saved:
                append_user_message(
                    project_id,
                    conversation_id,
                    user_input,
                    agent_run_id=agent_run_id,
                )
            append_assistant_message(
                project_id,
                conversation_id,
                failure_text,
                agent_run_id=agent_run_id,
                metadata={
                    "error": True,
                    "error_type": exc.__class__.__name__,
                },
            )
            error_data = {
                "message": failure_text,
                "error_type": exc.__class__.__name__,
            }
            if isinstance(exc, LLMServiceError):
                error_data.update({
                    "error_kind": exc.error_kind,
                    "retryable": exc.retryable,
                })
            emit({"type": "error", "data": error_data})
            return {
                "status": "failed",
                "result_summary": failure_text[:1000],
            }
        finally:
            agent_instance._event_callback = None
            agent_instance._confirm_callback = None
            unbind_agent_run_log(log_token)

    return runner


# 创建后台 AgentRun，返回可直接给 API 响应使用的运行记录。
def create_agent_run(
    user_input: str,
    project_id: str,
    conversation_id: str,
    *,
    project_title: str = "",
    conversation_title: str = "",
) -> dict[str, Any]:
    resolved_project_id, resolved_conversation_id = ensure_agent_run_scope(
        project_id,
        conversation_id,
        project_title=project_title,
        conversation_title=conversation_title,
    )
    agent_run_id = new_agent_run_id()
    runner = build_agent_run_runner(
        user_input,
        resolved_project_id,
        resolved_conversation_id,
        agent_run_id,
    )
    return agent_run_manager.create_agent_run(
        resolved_project_id,
        resolved_conversation_id,
        user_input,
        runner,
        agent_run_id=agent_run_id,
    )
