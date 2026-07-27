"""Tool confirmation helpers."""

from __future__ import annotations

import sys
from typing import Callable

from agent.provider.base import ToolCall


ConfirmCallback = Callable[[ToolCall], bool]


# 对昂贵或危险工具进行用户确认。
def confirm_tool(
    *,
    tc: ToolCall,
    confirm_callback: ConfirmCallback | None,
    start_spinner: Callable[[], None],
    stop_spinner: Callable[[], None],
) -> bool:
    """Return whether a tool call is allowed to run."""
    if confirm_callback:
        return confirm_callback(tc)

    params = tc.input or {}
    summary_parts: list[str] = []
    for key, value in params.items():
        short_value = str(value)
        if len(short_value) > 60:
            short_value = short_value[:57] + "..."
        summary_parts.append(f"{key}={short_value}")
    param_str = ", ".join(summary_parts) if summary_parts else ""

    prompt = f"执行 {tc.name}"
    if param_str:
        prompt += f" ({param_str})"
    prompt += "? (y/N): "

    try:
        stop_spinner()
        sys.stdout.write("\n  " + prompt)
        sys.stdout.flush()
        reply = sys.stdin.readline().strip().lower()
        start_spinner()
        return reply in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        start_spinner()
        return False
