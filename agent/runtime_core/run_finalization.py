"""Run finalization helpers."""

from __future__ import annotations

from typing import Any, Callable


EmitCallback = Callable[[str, dict[str, Any] | None], None]
LogCallback = Callable[[str], None]
DisplayCallback = Callable[[str], None]


# 完成一次 run 的最终展示、Trace 收尾和 final 事件发送。
def finalize_run(
    *,
    content: str,
    trace_recorder: Any,
    emit: EmitCallback,
    ai_response: DisplayCallback,
    debug_log: LogCallback,
) -> str:
    """Finalize trace, display final content, and emit final event."""
    final_content = content or ""
    if final_content:
        ai_response(final_content)

    trace_run_id = trace_recorder.run_id if trace_recorder else ""
    if trace_recorder:
        trace_status = "interrupted" if "【用户中断】" in final_content else "completed"
        trace_recorder.finalize(trace_status, final_response=final_content)

    emit("final", {"text": final_content, "trace_run_id": trace_run_id})
    return final_content
