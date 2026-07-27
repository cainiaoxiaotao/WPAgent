"""Message history helpers for runtime."""

from __future__ import annotations

import json
from typing import Callable

from agent.provider.base import Message, Response
from agent.runtime_core.tool_execution import make_tool_message


DebugCallback = Callable[[str], None]


# 把 LLM 回复写入消息历史。
def append_assistant_response(messages: list[Message], response: Response) -> None:
    """Append an assistant message produced by the provider."""
    messages.append(Message(
        role="assistant",
        content=response.content,
        tool_calls=response.tool_calls,
        reasoning_content=response.reasoning_content,
    ))


# 用最终清理后的文本替换最后一条 assistant 消息。
def replace_last_assistant_content(
    messages: list[Message],
    content: str,
    reasoning_content: str = "",
) -> None:
    """Replace the last assistant message content if the last message is assistant."""
    if not messages or messages[-1].role != "assistant":
        return
    messages[-1] = Message(
        role="assistant",
        content=content,
        reasoning_content=reasoning_content,
    )


# 清理最近一条 assistant 消息中没有对应 tool 响应的孤立 tool_calls。
def cleanup_orphan_tool_calls(
    messages: list[Message],
    *,
    debug_log: DebugCallback,
) -> None:
    """Append skipped tool messages for orphaned tool calls."""
    for i in range(len(messages) - 1, -1, -1):
        message = messages[i]
        if message.role == "assistant" and message.tool_calls:
            tool_ids = {tc.id for tc in message.tool_calls}
            found = set()
            for j in range(i + 1, len(messages)):
                if (
                    messages[j].role == "tool"
                    and messages[j].tool_call_id in tool_ids
                ):
                    found.add(messages[j].tool_call_id)
            missing = tool_ids - found
            if missing:
                for missing_id in missing:
                    tc = next(x for x in message.tool_calls if x.id == missing_id)
                    messages.append(make_tool_message(
                        tc,
                        json.dumps({
                            "status": "skipped",
                            "reason": "清理残留的孤立工具调用",
                        }, ensure_ascii=False),
                    ))
                debug_log(f"清理了 {len(missing)} 个孤立 tool_call")
            break
        break
