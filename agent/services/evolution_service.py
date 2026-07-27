"""Evolution business service."""

from __future__ import annotations

from typing import Any


# 列出 Evolution Candidates 或 Skills。
def list_evolution(resource_type: str = "candidates", status: str = "") -> dict[str, Any]:
    from agent.evolution.skill_registry import SkillRegistry

    registry = SkillRegistry()
    if resource_type == "skills":
        return {"skills": registry.list_skills()}
    return {"candidates": registry.list_candidates(status=status)}


# 对新生命周期 Trace 手动重跑候选经验提炼。
def distill_evolution_trace(
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
) -> dict[str, Any]:
    from agent.evolution.distiller import ExperienceDistiller

    candidate = ExperienceDistiller().distill(
        project_id,
        conversation_id,
        agent_run_id,
    )
    if candidate is None:
        return {
            "status": "skipped",
            "reason": "AgentRun 未完成、质量门未通过或没有可提炼参数",
        }
    return {"status": "candidate", "candidate": candidate}


# 执行 candidate 或 skill 上的 evolution 操作。
def evolution_action(body: dict[str, Any]) -> dict[str, Any]:
    from agent.evolution.controller import EvolutionController

    resource = body.get("resource")
    resource_id = body.get("id", "")
    action = body.get("action")
    controller = EvolutionController()

    if resource == "candidates":
        if action == "evaluate":
            report = controller.evaluate_candidate(resource_id)
            return {
                "status": "ok",
                "candidate_id": resource_id,
                "report": report,
            }
        if action == "publish":
            if body.get("confirm") is not True:
                raise ValueError("发布需要 confirm=true")
            skill = controller.publish_candidate(resource_id)
            return {"status": "published", "skill": skill}
        if action == "reject":
            reason = str(body.get("reason", "")).strip()
            if not reason:
                raise ValueError("拒绝原因不能为空")
            candidate = controller.reject_candidate(resource_id, reason)
            return {"status": "rejected", "candidate": candidate}

    if resource == "skills" and action == "rollback":
        if body.get("confirm") is not True:
            raise ValueError("回滚需要 confirm=true")
        version = body.get("version")
        skill = controller.rollback_skill(
            resource_id,
            int(version) if version is not None else None,
        )
        return {"status": "rolled_back", "skill": skill}

    raise ValueError(f"未知操作: {resource}/{action}")
