"""Skill 控制工具。"""

from __future__ import annotations

from agent.output import info
import json
from typing import Any

from agno.tools import tool

from app.skills.loader import SkillLoader


def _json_response(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _error(exc: Exception) -> str:
    return _json_response({
        "status": "error",
        "error": str(exc),
        "error_type": exc.__class__.__name__,
    })


def _parse_skill_names(raw: str) -> list[str]:
    """解析并去重 load_skill 的 Skill 名称参数。"""
    if not raw:
        raise ValueError("skill_names_json 不能为空")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"skill_names_json 不是合法 JSON: {exc}") from exc
    if isinstance(parsed, str):
        names = [parsed]
    elif isinstance(parsed, list):
        names = parsed
    else:
        raise ValueError("skill_names_json 必须是 JSON string 或 JSON array")
    if not names or not all(isinstance(name, str) and name for name in names):
        raise ValueError("skill_names_json 必须包含至少一个非空 Skill 名称")
    return list(dict.fromkeys(names))


def _frontmatter_summary(metadata: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": metadata.get("name"),
        "description": metadata.get("description"),
        "tool_groups": metadata.get("tool_groups", []),
        "requires_skills": metadata.get("requires_skills", []),
    }


@tool(name="load_skill", show_result=True)
def _handle_load_skill(
    skill_names_json: str,
    mode: str = "stage",
    reason: str = "",
) -> str:
    """加载一个或多个 Skill 的完整指令，并请求 Runtime 切换对应工具。

    Args:
        skill_names_json: Skill 名称的 JSON 字符串或 JSON 数组，例如 "data-preparation" 或 ["data-preparation"]。
        mode: 加载模式。stage 表示切换到当前阶段所需 Skill；append 表示追加辅助 Skill。
        reason: 加载原因，供日志和调试使用。
    """
    # info("[tool calling]: load_skill")
    skill_names: list[str] = []
    try:
        if mode not in {"stage", "append"}:
            raise ValueError("mode 只能是 stage 或 append")

        loader = SkillLoader()
        skill_names = loader.resolve_required_skill_names(
            _parse_skill_names(skill_names_json)
        )
        documents = loader.load_many(skill_names)

        loaded = []
        for doc in documents:
            item: dict[str, Any] = {
                "name": doc.name,
                "kind": doc.kind,
                "path": doc.path,
                "metadata": _frontmatter_summary(doc.metadata),
                "content": doc.content,
            }
            loaded.append(item)

        info(
            "[CAPABILITY] action=skill_read source=load_skill "
            f"skills={json.dumps(skill_names, ensure_ascii=False)} "
            f"mode={mode} status=success"
        )
        return _json_response({
            "status": "ok",
            "requested_skill_names": skill_names,
            "loaded_skills": loaded,
            "mode": mode,
            "reason": reason,
            "note": "完整 Skill 指令已返回；Runtime 调用路径会在下一轮刷新可用工具列表。",
        })
    except Exception as exc:
        info(
            "[CAPABILITY] action=skill_read source=load_skill "
            f"skills={json.dumps(skill_names, ensure_ascii=False)} "
            f"mode={mode} status=failed reason={json.dumps(str(exc), ensure_ascii=False)}"
        )
        return _error(exc)


SKILL_CONTROL_TOOLS = [
    _handle_load_skill,
]
