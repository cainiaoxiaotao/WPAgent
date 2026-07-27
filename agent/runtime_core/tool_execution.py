"""Tool execution helpers for the runtime loop."""

from __future__ import annotations

import json
from typing import Any, Callable

from agno.tools.function import Function

from agent.provider.base import Message, ToolCall


EmitCallback = Callable[[str, dict[str, Any] | None], None]
LogCallback = Callable[[str], None]
ToolContextSetter = Callable[[str | None, str | None], None]
SetEmitCallback = Callable[[EmitCallback | None], None]


# 将工具调用结果包装成 provider 需要的 tool message。
def make_tool_message(tc: ToolCall, content: str) -> Message:
    """Return a tool message that answers one tool call."""
    return Message(
        role="tool",
        tool_call_id=tc.id,
        name=tc.name,
        content=content,
    )


# 发送工具开始事件；后台 AgentRun 管理器会落盘为 TraceEvent。
def emit_tool_start(
    *,
    tc: ToolCall,
    emit: EmitCallback,
    trace_recorder: Any,
    debug_log: LogCallback,
) -> None:
    """Emit tool_start."""
    tool_input = dict(tc.input) if tc.input else {}
    emit("tool_start", {
        "tool": tc.name,
        "input": tool_input,
        "tool_call_id": tc.id,
    })


# 执行真实工具函数，并把异常转成 JSON 错误结果。
def execute_tool_function(
    *,
    tc: ToolCall,
    fn: Function,
    emit: EmitCallback,
    set_emit: SetEmitCallback,
    set_tool_context: ToolContextSetter,
    error_log: LogCallback,
) -> str:
    """Execute a tool function and return its string result."""
    try:
        set_emit(emit)
        set_tool_context(tc.id, tc.name)
        try:
            result = fn.entrypoint(**tc.input)
            return str(result) if result is not None else ""
        except Exception as exc:
            error_log(f"工具 {tc.name} 执行异常: {exc}")
            return json.dumps({"status": "error", "error": str(exc)})
    finally:
        set_tool_context(None, None)
        set_emit(None)


# 解析工具返回值，用于判断 tool_end 状态和 trace 内容。
def parse_tool_result_status(result_str: str) -> tuple[str, Any]:
    """Return runtime status and parsed payload for a tool result string."""
    is_error = False
    try:
        parsed = json.loads(result_str)
        if (
            isinstance(parsed, dict)
            and parsed.get("status") in ("failed", "error", "rejected")
        ):
            is_error = True
    except Exception:
        parsed = result_str
    return ("error" if is_error else "success"), parsed


# 发送工具结束事件；后台 AgentRun 管理器会落盘为 TraceEvent。
def emit_tool_end(
    *,
    tc: ToolCall,
    result_str: str,
    emit: EmitCallback,
    trace_recorder: Any,
    debug_log: LogCallback,
) -> None:
    """Emit tool_end."""
    status, parsed = parse_tool_result_status(result_str)
    emit("tool_end", {
        "tool": tc.name,
        "status": status,
        "tool_call_id": tc.id,
        "output": parsed,
    })
