"""LLM call helpers for the runtime loop."""

from __future__ import annotations

import json
import time
import unicodedata
from typing import Any, Callable, Protocol

from agent.output import get_terminal_content_width
from agent.provider.base import Message, Response
from agent.provider.errors import LLMServiceError


EmitCallback = Callable[[str, dict[str, Any] | None], None]
LogCallback = Callable[[str], None]
# 普通日志行在终端还会增加两个前导空格，因此正文最多占 118 列。
TERMINAL_LOG_CONTENT_WIDTH = 118
TERMINAL_MESSAGE_LIMIT = 3


class InfoLogCallback(Protocol):
    """Logger that may use separate terminal and readable-log messages."""

    def __call__(self, msg: str, log_msg: str | None = None) -> None: ...


def _format_message_value(
    value: Any,
    max_display_width: int | None = None,
) -> str:
    """Format one message field, optionally shortening terminal output."""
    rendered = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )
    if max_display_width is None:
        return rendered
    return _truncate_to_display_width(rendered, max_display_width)


def _format_messages(
    messages: list[Message],
    *,
    max_line_width: int | None = None,
    max_messages: int | None = None,
    header_details: str = "",
) -> str:
    """Format messages as compact blocks with one present field per line."""
    lines = [f"[LLM_LOOP_Input]: count={len(messages)}{header_details}"]
    visible_messages = messages
    first_index = 1
    if max_messages is not None and max_messages >= 0:
        visible_messages = messages[-max_messages:] if max_messages else []
        first_index = len(messages) - len(visible_messages) + 1
    for index, message in enumerate(visible_messages, start=first_index):
        lines.append(f"- Message[{index}]")
        for field_name, value in message.to_dict().items():
            prefix = f"    {field_name}: "
            value_width = None
            if max_line_width is not None:
                value_width = max(
                    10,
                    max_line_width - _display_width(prefix),
                )
            rendered = _format_message_value(value, value_width)
            lines.append(f"{prefix}{rendered}")
    return "\n".join(lines)


def _display_width(text: str) -> int:
    """Estimate terminal width while accounting for full-width characters."""
    width = 0
    for char in text:
        if unicodedata.combining(char):
            continue
        width += 2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1
    return width


def _truncate_to_display_width(text: str, max_width: int) -> str:
    """Shorten text to a terminal width and mark omitted content."""
    if _display_width(text) <= max_width:
        return text

    target_width = max(0, max_width - 3)
    chars: list[str] = []
    current_width = 0
    for char in text:
        char_width = 0 if unicodedata.combining(char) else (
            2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1
        )
        if current_width + char_width > target_width:
            break
        chars.append(char)
        current_width += char_width
    return f"{''.join(chars)}..."


def _format_tool_summary(
    tool_schemas: list[dict[str, Any]],
    *,
    max_line_width: int = TERMINAL_LOG_CONTENT_WIDTH,
) -> str:
    """Format tool schemas as a compact name/description list for logs."""
    lines = [f"[LLM tools]: count={len(tool_schemas)}"]
    for item in tool_schemas:
        function = item.get("function", {}) if isinstance(item, dict) else {}
        name = function.get("name", "<unknown>")
        description = str(function.get("description", "") or "")
        description = description.replace("\r\n", "\n").replace("\r", "\n")
        description = description.replace("\n", r"\n")
        prefix = f"- {name}: "
        description_width = max(
            10,
            max_line_width - _display_width(prefix),
        )
        lines.append(
            f"{prefix}{_truncate_to_display_width(description, description_width)}"
        )
    return "\n".join(lines)


# 调用一轮 LLM，并把异常转换成 Runtime 可处理的返回值。
def call_llm_round(
    *,
    provider: Any,
    messages: list[Message],
    tool_schemas: list[dict[str, Any]],
    temperature: float,
    round_index: int,
    max_tool_rounds: int,
    emit: EmitCallback,
    info_log: InfoLogCallback,
    warn_log: LogCallback,
    error_log: LogCallback,
    start_spinner: Callable[[], None],
    context_compactor: Any = None,
    runtime_context: dict[str, Any] | None = None,
    project_id: str = "",
    conversation_id: str = "",
    agent_run_id: str = "",
) -> Response | str | None:
    """Call the provider once. Return None when a timeout should be retried."""
    start_spinner()
    emit("llm_start", None)
    try:
        if context_compactor is not None:
            compaction = context_compactor.prepare(
                messages=messages,
                system_prompt=str(provider.config.system_prompt or ""),
                tool_schemas=tool_schemas,
                runtime_context=runtime_context,
                project_id=project_id,
                conversation_id=conversation_id,
                agent_run_id=agent_run_id,
            )
            if compaction.changed:
                info_log(
                    "[CONTEXT] "
                    f"action={compaction.action} "
                    f"before_tokens={compaction.before_tokens} "
                    f"after_tokens={compaction.after_tokens} "
                    f"summarized_units={compaction.summarized_units} "
                    f"shrunk_tool_results={compaction.shrunk_tool_results}"
                )

        terminal_content_width = get_terminal_content_width()
        model_name = str(getattr(getattr(provider, "config", None), "model", "unknown"))
        input_details = (
            f" round={round_index} model={model_name} "
            f"temperature={temperature} tools={len(tool_schemas)}"
        )
       # info_log("--------------------------------------------------------------------------------")
        info_log(f"[LLM_LOOP_Input]: count={len(messages)}{input_details}")
        # 暂时关闭 [LLM_LOOP_Input] 下的逐条 Message 输出。
        # display_messages = _format_messages(
        #     messages,
        #     max_line_width=terminal_content_width,
        #     max_messages=TERMINAL_MESSAGE_LIMIT,
        #     header_details=input_details,
        # )
        # full_messages = _format_messages(messages, header_details=input_details)
        # info_log(display_messages, full_messages)
        # info_log("--------------------------------------------------------------------------------")
        # 暂时关闭 [LLM tools] 工具列表输出；工具 Schema 仍会正常传给 LLM。
        # info_log(
        #     _format_tool_summary(
        #         tool_schemas,
        #         max_line_width=terminal_content_width,
        #     )
        # )
        call_started = time.perf_counter()
        try:
            response = provider.chat(
                messages=messages,
                tools=tool_schemas,
                temperature=temperature,
            )
        except Exception as exc:
            if (
                context_compactor is None
                or not context_compactor.is_context_overflow(exc)
            ):
                raise
            emergency = context_compactor.prepare(
                messages=messages,
                system_prompt=str(provider.config.system_prompt or ""),
                tool_schemas=tool_schemas,
                runtime_context=runtime_context,
                project_id=project_id,
                conversation_id=conversation_id,
                agent_run_id=agent_run_id,
                force=True,
            )
            if not emergency.changed:
                raise
            info_log(
                "[CONTEXT] action=overflow_retry "
                f"before_tokens={emergency.before_tokens} "
                f"after_tokens={emergency.after_tokens} "
                f"summarized_units={emergency.summarized_units}"
            )
            response = provider.chat(
                messages=messages,
                tools=tool_schemas,
                temperature=temperature,
            )
        duration = time.perf_counter() - call_started
        usage = getattr(response, "usage", None)
        if usage and project_id and conversation_id and agent_run_id:
            try:
                from app.common.trace import TraceManager

                if TraceManager.get_trace(project_id, conversation_id, agent_run_id):
                    TraceManager.append_event(
                        project_id,
                        conversation_id,
                        agent_run_id,
                        "llm_usage",
                        "runtime",
                        {
                            "round": round_index,
                            "duration_seconds": round(duration, 3),
                            "prompt_tokens": usage.get("prompt_tokens"),
                            "completion_tokens": usage.get("completion_tokens"),
                            "total_tokens": usage.get("total_tokens"),
                        },
                    )
            except Exception:
                pass
        usage_text = ""
        if usage:
            usage_text = (
                "usage="
                + json.dumps(
                    {
                        "prompt": usage.get("prompt_tokens"),
                        "completion": usage.get("completion_tokens"),
                        "total": usage.get("total_tokens"),
                    },
                    ensure_ascii=False,
                )
                + " "
            )
        output_prefix = (
            f"[LLM_LOOP_Output]: round={round_index} duration={duration:.1f}s "
            f"{usage_text}stop_reason={response.stop_reason or 'unknown'} content="
        )
        full_output = (
            f"{output_prefix}"
            f"{json.dumps(response.content, ensure_ascii=False, default=str)}"
        )
        display_output = _truncate_to_display_width(
            full_output,
            terminal_content_width + 2,
        )
        info_log(display_output, full_output)
        # info_log("--------------------------------------------------------------------------------")
        return response
    except LLMServiceError as exc:
        warn_log(exc.user_message)
        raise
    except Exception as exc:
        msg = f"LLM 调用异常: {exc}"
        error_log(msg)
        raise
