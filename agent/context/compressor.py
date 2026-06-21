"""上下文压缩/增强器 — 自动注入计划进度、最近错误、相关知识。

被 runtime._inject_context_summary() 调用，在每次 AI 回复后生成摘要
并注入到消息历史中，确保 LLM 在下一轮不丢失关键上下文。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

_V4_ROOT = Path(__file__).resolve().parent.parent.parent


def _extract_plan_summary(plan_state: dict[str, Any]) -> str:
    """从 _PLAN_STATE 提取进度摘要。"""
    if not plan_state:
        return "无活跃计划"

    lines: list[str] = []
    for plan_id, plan in plan_state.items():
        desc = plan.get("description", "")[:60]
        status = plan.get("status", "unknown")
        complete = plan.get("completed_steps", 0)
        failed = plan.get("failed_steps", 0)
        total = plan.get("total_steps", 0)

        lines.append(f"- 计划 {plan_id}: {desc}")
        lines.append(f"  状态: {status} | 进度: {complete}/{total} 完成, {failed} 失败")

        steps = plan.get("steps", [])
        for s in steps:
            st = s.get("status", "pending")
            icon = {"completed": "[ok]", "in_progress": "[→]", "failed": "[✗]", "skipped": "[-]"}.get(st, "[·]")
            note = s.get("note", "")
            ns = f" — {note[:60]}" if note else ""
            lines.append(f"  {icon} {s['step']}. {s['name']}{ns}")

    return "\n".join(lines)


def _extract_recent_errors(messages: list[dict] | None) -> str:
    """从最近的消息历史中提取工具失败信息。

    Args:
        messages: Message 对象的列表（已用 to_dict() 转换）
    """
    if not messages:
        return ""

    errors = []
    for msg in reversed(messages):
        if isinstance(msg, dict) and msg.get("role") == "tool":
            content = msg.get("content", "")
            if isinstance(content, str) and content.startswith("{"):
                try:
                    import json
                    data = json.loads(content)
                    if data.get("status") in ("failed", "error"):
                        tool_name = msg.get("name", "?")
                        err_msg = data.get("error", data.get("message", ""))
                        analysis = data.get("_error_analysis", {})
                        if analysis:
                            fix = analysis.get("fix", "")
                            errors.append(f"- [{tool_name}] {err_msg} → {fix}")
                        else:
                            errors.append(f"- [{tool_name}] {err_msg}")
                except (json.JSONDecodeError, TypeError):
                    pass

        if len(errors) >= 3:
            break

    if not errors:
        return ""

    return "\n".join(reversed(errors))


def _extract_knowledge_hints(plan_state: dict[str, Any]) -> str:
    """从当前计划中提取关键词，自动匹配 knowledge 文件。

    扫描 experience/ 目录中最近的相关经验文件，返回摘要。
    """
    if not plan_state:
        return ""

    # 收集所有计划描述中的关键词
    keywords = set()
    for plan_id, plan in plan_state.items():
        desc = plan.get("description", "")
        plan_type = plan.get("plan_type", "")
        keywords.add(plan_type)
        # 提取关键中文词
        for kw in ["成都", "4层", "嵌套", "1km", "3km", "9km", "27km",
                    "Thompson", "MYJ", "RRTMG", "Noah",
                    "CFL", "NaN", "崩溃", "失败", "修正"]:
            if kw in desc:
                keywords.add(kw)

    if not keywords:
        return ""

    # 扫描 experience 目录
    exp_dir = _V4_ROOT / "knowledge" / "experience"
    if not exp_dir.exists():
        return ""

    matched = []
    for f in sorted(exp_dir.glob("*.md"), reverse=True)[:5]:
        try:
            content = f.read_text(encoding="utf-8", errors="replace")
            title_line = content.split("\n")[0].lstrip("#").strip()
            for kw in keywords:
                if kw.lower() in content.lower():
                    tags_line = ""
                    for line in content.split("\n"):
                        if line.startswith("**标签**"):
                            tags_line = line.strip()
                            break
                    matched.append(f"- {title_line}")
                    if tags_line:
                        matched.append(f"  {tags_line}")
                    break
        except Exception:
            pass

    if not matched:
        return ""

    return "\n".join(matched)


def build_context_summary(
    plan_state: dict[str, Any],
    tool_cache: dict[str, Any] | None = None,
    messages: list[dict] | None = None,
) -> str:
    """构建结构化上下文摘要，注入到 LLM 消息历史中。

    Args:
        plan_state: _PLAN_STATE (planner.py) 的 dict 化副本
        tool_cache: _TRIAL_STATE['_tool_cache'] 的 dict 化副本
        messages: 消息历史（用于提取最近错误）

    Returns:
        格式化的摘要文本，作为 system message 注入
    """
    lines = ["## 当前状态摘要"]

    # 计划进度
    plan_summary = _extract_plan_summary(plan_state)
    lines.append("")
    lines.append("### 计划进度")
    lines.append(plan_summary)

    # 最近错误
    if messages:
        errors = _extract_recent_errors(messages)
        if errors:
            lines.append("")
            lines.append("### 最近错误与修复建议")
            lines.append(errors)

    # 相关知识
    knowledge = _extract_knowledge_hints(plan_state)
    if knowledge:
        lines.append("")
        lines.append("### 相关经验")
        lines.append(knowledge)

    # 工具缓存
    if tool_cache:
        cached = []
        for key in tool_cache:
            if key.startswith("run_wrf|"):
                parts = key.split("|")
                cached.append(f"- run_wrf: case={parts[1]}, trial={parts[2]} (cached)")
            elif key.startswith("validate_namelist|"):
                cached.append("- validate_namelist: cached")
            elif key.startswith("download_trial|"):
                cached.append("- download_trial: cached")
        if cached:
            lines.append("")
            lines.append("### 缓存的操作")
            lines.append("\n".join(cached))

    return "\n".join(lines)
