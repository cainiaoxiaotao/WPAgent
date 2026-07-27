"""Final response text helpers.

These helpers contain the text cleanup rules used when an LLM round ends
without tool calls.
"""

from __future__ import annotations

import re
from typing import Callable

from agent.provider.base import Message, Response
from agent.runtime_core.messages import replace_last_assistant_content


TEXT_TOOL_MAX_RETRIES = 2
"""Maximum retries when the model writes a tool call as plain text."""

EMPTY_FINAL_MAX_RETRIES = 1
"""Maximum retries when a stop response contains no user-visible text."""

_RE_DSL = re.compile(
    r'<DSML\s+tool_calls>\s*</tool_calls>|<DSML\s+tool_calls>.*?</tool_calls>'
    r'|<tool_calls>|</tool_calls>'
    r'|<invoke\s+name="[^"]*"\s*/>|<invoke\s+name="[^"]*"\s*>|</invoke>'
    r'|<parameter\s+[^>]*/>|<parameter\s+[^>]*>.*?</parameter>'
    r'|\[\w+\s*\([^)]*\)\]',
    re.DOTALL,
)
"""Regex for DSL-style tool call markup accidentally returned as text."""

_RE_TEXT_TOOL = re.compile(r'\[\s*(\w+)\s*\(([^)]*)\)\s*\]')
"""Regex for bracket-style text tool calls, such as [tool_name(arg=val)]."""

_RE_MARKDOWN_IMAGE = re.compile(r'!\[.*?\]\(.*?\)')
"""Regex for markdown image links that should survive final text cleanup."""


# 移除 LLM 回复中混入的 DSL 工具调用文本。
def strip_dsl_markup(text: str) -> str:
    """Return response text with accidental DSL tool-call markup removed."""
    cleaned = _RE_DSL.sub("", text)
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned).strip()
    return cleaned


# 从最终文本中识别“写成普通文本”的工具调用。
def find_text_tool_call_name(content: str) -> str | None:
    """Return the text tool-call name when content contains [tool_name(...)]."""
    match = _RE_TEXT_TOOL.search(content) if content else None
    if not match:
        return None
    return match.group(1)


# 生成纠正提示，要求 LLM 使用真实 function calling，而不是在文本中写工具调用。
def build_text_tool_correction_prompt(tool_name: str) -> str:
    """Return a system prompt that asks the model to use function calling."""
    return (
        f"【纠正】你刚刚以文本形式输出了 [{tool_name}(...)] "
        "而不是通过实际的 function calling 机制调用工具。"
        f"请使用正确的 function calling 调用 {tool_name}，"
        "不要在回复文本中写 [tool_name(args)]。"
    )


# 从文本中取出 markdown 图片链接。
def extract_markdown_images(content: str) -> list[str]:
    """Return markdown image links found in content."""
    return _RE_MARKDOWN_IMAGE.findall(content)


# 如果最终文本整理时丢失了图片链接，将原图片链接补回末尾。
def preserve_markdown_images(content: str, original_images: list[str]) -> str:
    """Return content with any missing original markdown image links appended."""
    if not original_images:
        return content
    missing = [img for img in original_images if img not in content]
    if missing:
        return content + "\n\n" + "\n".join(missing)
    return content


# 处理没有 tool_calls 的最终文本，并返回最终内容和新的文本工具调用重试次数。
def handle_final_response(
    *,
    response: Response,
    messages: list[Message],
    text_tool_retries: int,
    empty_final_retries: int,
    emit: Callable[[str, dict], None],
    warn_log: Callable[[str], None],
    debug_log: Callable[[str], None],
) -> tuple[str | None, int, int]:
    """Handle a final text response. None means the caller should retry."""
    content = strip_dsl_markup(response.content or "")

    if not content:
        if empty_final_retries < EMPTY_FINAL_MAX_RETRIES:
            empty_final_retries += 1
            warn_log(
                "LLM 返回了空最终回复，正在要求其补充面向用户的执行总结"
            )
            if messages and messages[-1].role == "assistant":
                messages.pop()
            messages.append(Message(
                role="system",
                content=(
                    "【纠正】上一轮以 stop 结束，但没有返回任何可见文本。"
                    "请根据已经完成的工具结果、生命周期状态和 Artifact，"
                    "立即输出一段非空的最终回复，说明完成内容、结果位置、"
                    "未完成项和下一步。不要调用工具，不要返回空内容。"
                ),
            ))
            emit("thinking", {
                "text": "[EMPTY_FINAL_RESPONSE: retrying final summary...]",
            })
            return None, text_tool_retries, empty_final_retries

        warn_log("空最终回复重试后仍无内容，使用确定性兜底消息")
        fallback = (
            "本次处理已经结束，但 LLM 未能生成最终总结。"
            "已完成的生命周期状态和产物均已保留，"
            "请发送“总结当前结果”以重新生成说明。"
        )
        replace_last_assistant_content(messages, fallback)
        return fallback, 0, 0

    text_tool_name = find_text_tool_call_name(content)
    if text_tool_name and text_tool_retries < TEXT_TOOL_MAX_RETRIES:
        text_tool_retries += 1
        warn_log(
            f"检测到文本工具调用 '{text_tool_name}'"
            f"（第 {text_tool_retries}/{TEXT_TOOL_MAX_RETRIES} 次），正在纠正..."
        )
        if messages and messages[-1].role == "assistant":
            messages.pop()
        messages.append(Message(
            role="system",
            content=build_text_tool_correction_prompt(text_tool_name),
        ))
        emit("thinking", {
            "text": f"[TEXT_TOOL_CALL_CORRECTION: {text_tool_name}, retrying...]",
        })
        return None, text_tool_retries, empty_final_retries

    if text_tool_name:
        warn_log(f"文本工具调用重试 {TEXT_TOOL_MAX_RETRIES} 次后仍未纠正，放弃重试")
        text_tool_retries = 0

    original_images = extract_markdown_images(content)
    if content:
        try:
            # 调试阶段禁用二次 LLM 润色，避免覆盖第一次真实回复。
            # final_response = provider.chat(
            #     messages=messages,
            #     tools=None,
            #     temperature=0.7,
            # )
            final_response = Response(content=content)
            final_content = strip_dsl_markup(final_response.content or "")
            if final_content:
                final_content = preserve_markdown_images(final_content, original_images)
                replace_last_assistant_content(
                    messages,
                    final_content,
                    response.reasoning_content,
                )
                return final_content, 0, 0
        except Exception as exc:
            debug_log(f"最终回复整理失败，回退使用原始回复: {exc}")

    return strip_dsl_markup(content), 0, 0
