"""Tool result post-processing helpers.

These helpers keep tool result enrichment outside the main runtime loop.
They only inspect and rewrite tool result strings; they do not execute tools.
"""

from __future__ import annotations

import json
from typing import Any, Callable


LogCallback = Callable[[str], None]


# 工具失败时自动调用 error_analyzer，在结果中附加修复建议。
def analyze_and_enhance_tool_result(
    tool_name: str,
    result_str: str,
    tool_input: dict[str, Any],
) -> str | None:
    """Return an enhanced JSON result when a tool result looks like an error."""
    try:
        result = json.loads(result_str)
    except (json.JSONDecodeError, TypeError):
        return None

    if not isinstance(result, dict):
        return None

    is_error = (
        result.get("status") in ("failed", "error", "rejected")
        or "error" in result
        or ("valid" in result and result.get("valid") is False)
    )
    if not is_error:
        return None

    error_msg = result.get("error") or result.get("message") or ""
    if not error_msg and result.get("errors"):
        error_msg = "; ".join(_format_error_item(item) for item in result["errors"][:3])
    if not error_msg:
        return None

    try:
        from app.functions.error_analyzer import analyze_tool_error

        analysis = analyze_tool_error(tool_name, error_msg, {
            **tool_input,
            "result": result,
        })
        if analysis.get("suggested_fix") or analysis.get("suggested_params"):
            result["_error_analysis"] = {
                "category": analysis["category"],
                "severity": analysis["severity"],
                "fix": analysis["suggested_fix"],
                "suggested_params": analysis["suggested_params"],
                "needs_human": analysis["needs_human"],
            }
            return json.dumps(result, ensure_ascii=False)
    except ImportError:
        pass

    return None


def _format_error_item(item: Any) -> str:
    """把字符串或结构化错误统一转换为 error_analyzer 可读的一行文本。"""
    if isinstance(item, dict):
        category = item.get("category")
        message = item.get("message") or item.get("error") or item
        if category:
            return f"{category}: {message}"
        return str(message)
    return str(item)


# 为工具结果添加 _llm_summary 摘要字段，便于下一轮 LLM 快速理解结果。
def add_tool_result_summary(tool_name: str, result_str: str) -> str | None:
    """Return a JSON result with an added summary when summarization is available."""
    try:
        result = json.loads(result_str)
    except (json.JSONDecodeError, TypeError):
        return None

    if not isinstance(result, dict):
        return None
    if "_llm_summary" in result:
        return None

    try:
        from app.functions.tool_output_summarizer import summarize_tool_result

        summary = summarize_tool_result(tool_name, result)
        if summary:
            result["_llm_summary"] = summary
            return json.dumps(result, ensure_ascii=False)
    except ImportError:
        pass

    return None


# 将工具给出的下一步 Skill 建议强化为 Runtime 提示，避免下一轮 LLM 忽略。
def add_runtime_next_step_hint(result_str: str) -> str | None:
    """Return a JSON result with a runtime hint when a next Skill is recommended."""
    try:
        result = json.loads(result_str)
    except (json.JSONDecodeError, TypeError):
        return None

    if not isinstance(result, dict):
        return None
    if "runtime_next_step_hint" in result:
        return None

    next_skill = result.get("recommended_next_skill")
    next_action = result.get("recommended_next_action")
    if not next_skill:
        return None

    result["runtime_next_step_hint"] = (
        f"下一轮应优先调用 load_skill 加载 {next_skill}。"
        f"{next_action or ''}"
    )
    return json.dumps(result, ensure_ascii=False)


# 对工具结果依次做错误增强和摘要注入。
def postprocess_tool_result(
    *,
    tool_name: str,
    result_str: str,
    tool_input: dict[str, Any],
    debug_log: LogCallback,
) -> str:
    """Return a tool result after error analysis and summary enrichment."""
    try:
        enhanced = analyze_and_enhance_tool_result(tool_name, result_str, tool_input)
        if enhanced is not None:
            result_str = enhanced
    except Exception as exc:
        debug_log(f"工具结果错误分析失败: {exc}")

    try:
        summarized = add_tool_result_summary(tool_name, result_str)
        if summarized is not None:
            result_str = summarized
    except Exception as exc:
        debug_log(f"工具结果摘要失败: {exc}")

    try:
        hinted = add_runtime_next_step_hint(result_str)
        if hinted is not None:
            result_str = hinted
    except Exception as exc:
        debug_log(f"工具结果下一步提示注入失败: {exc}")

    return result_str
