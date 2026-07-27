"""Runtime event helpers.

These helpers keep the event formatting rules outside the main runtime loop.
They do not know how to run tools or call the LLM; they only decide how a
runtime event is recorded and forwarded.
"""

from __future__ import annotations

from typing import Any, Callable


EventCallback = Callable[[dict[str, Any]], None]


# 发送 Runtime 事件：只转发给前端事件回调。
# 后台 AgentRun 管理器会把同一事件落盘为新的 TraceEvent。
def emit_runtime_event(
    *,
    event_type: str,
    data: dict[str, Any] | None = None,
    trace_recorder: Any = None,
    event_callback: EventCallback | None = None,
    current_tool_call_id: str | None = None,
    current_tool_name: str | None = None,
) -> None:
    payload = data or {}
    if not event_callback:
        return

    if event_type == "thinking":
        payload.setdefault("tool_call_id", current_tool_call_id)
        payload.setdefault("tool", current_tool_name)
    event_callback({"type": event_type, "data": payload})


# 只发送第一段 reasoning_content，避免多轮工具循环里重复刷屏。
def emit_reasoning_once(
    *,
    emit: Callable[[str, dict[str, Any]], None],
    response: Any,
    display_reasoning: bool,
) -> bool:
    reasoning_content = getattr(response, "reasoning_content", "")
    if display_reasoning and reasoning_content:
        emit("reasoning", {"text": reasoning_content})
        return False
    return display_reasoning
