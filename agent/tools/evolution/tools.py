"""Read-only and evaluation tools for the evolution subsystem.

Publishing and rollback are intentionally excluded from the LLM tool belt.
Those operations require the controlled HTTP API or direct administrator use.
"""

from __future__ import annotations

from agent.output import info
import json

from agno.tools import tool

from agent.evolution.controller import EvolutionController
from agent.evolution.skill_registry import SkillRegistry
from agent.output import log_tool


@tool(name="list_evolution_candidates", show_result=True)
@log_tool("列出进化候选")
def _handle_list_evolution_candidates(status: str = "") -> str:
    """列出等待评测、已批准、已发布或已拒绝的候选经验。"""
    # info("[tool calling]: list_evolution_candidates")
    items = SkillRegistry().list_candidates(status=status)
    return json.dumps({
        "status": "ok",
        "count": len(items),
        "candidates": items,
    }, ensure_ascii=False)


@tool(name="list_skills", show_result=True)
@log_tool("列出已发布 Skill")
def _handle_list_skills() -> str:
    """列出通过评测并发布的 Skill。"""
    # info("[tool calling]: list_skills")
    items = SkillRegistry().list_skills()
    return json.dumps({
        "status": "ok",
        "count": len(items),
        "skills": items,
    }, ensure_ascii=False)


@tool(name="match_skills", show_result=True)
@log_tool("匹配 Skill")
def _handle_match_skills(context_json: str) -> str:
    """根据任务条件匹配已发布 Skill，不修改任何配置。"""
    # info("[tool calling]: match_skills")
    try:
        context = json.loads(context_json)
    except json.JSONDecodeError as exc:
        return json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False)
    if not isinstance(context, dict):
        return json.dumps({"status": "error", "error": "context_json 必须是 JSON 对象"}, ensure_ascii=False)
    items = SkillRegistry().match(context)
    return json.dumps({
        "status": "ok",
        "count": len(items),
        "matches": items,
    }, ensure_ascii=False)


@tool(name="evaluate_evolution_candidate", show_result=True)
@log_tool("评测进化候选")
def _handle_evaluate_evolution_candidate(candidate_id: str) -> str:
    """运行确定性回归评测。通过只表示可提交审核，不会自动发布。"""
    # info("[tool calling]: evaluate_evolution_candidate")
    try:
        report = EvolutionController().evaluate_candidate(candidate_id)
    except KeyError:
        return json.dumps({"status": "error", "error": f"候选不存在: {candidate_id}"}, ensure_ascii=False)
    except ValueError as exc:
        return json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False)
    return json.dumps({
        "status": "ok",
        "candidate_id": candidate_id,
        "report": report,
        "auto_published": False,
    }, ensure_ascii=False)


EVOLUTION_TOOLS = [
    _handle_list_evolution_candidates,
    _handle_list_skills,
    _handle_match_skills,
    _handle_evaluate_evolution_candidate,
]
