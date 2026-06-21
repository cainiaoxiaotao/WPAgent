"""Evaluation-gated evolution controller."""

from __future__ import annotations

from agent.evolution.evaluator import EvolutionEvaluator
from agent.evolution.skill_registry import SkillRegistry


class EvolutionController:
    def __init__(
        self,
        registry: SkillRegistry | None = None,
        evaluator: EvolutionEvaluator | None = None,
    ):
        self.registry = registry or SkillRegistry()
        self.evaluator = evaluator or EvolutionEvaluator()

    def evaluate_candidate(self, candidate_id: str) -> dict:
        candidate = self.registry.get_candidate(candidate_id)
        if not candidate:
            raise KeyError(candidate_id)
        if candidate.get("status") in {"rejected", "published"}:
            raise ValueError(f"candidate status does not allow evaluation: {candidate['status']}")
        report = self.evaluator.evaluate(candidate)
        candidate["evaluation"] = report
        candidate["status"] = "approved" if report["passed"] else "candidate"
        self.registry.save_candidate(candidate)
        return report

    def publish_candidate(self, candidate_id: str) -> dict:
        candidate = self.registry.get_candidate(candidate_id)
        if not candidate:
            raise KeyError(candidate_id)
        report = candidate.get("evaluation") or self.evaluate_candidate(candidate_id)
        return self.registry.publish_candidate(candidate_id, report)

    def reject_candidate(self, candidate_id: str, reason: str) -> dict:
        return self.registry.reject_candidate(candidate_id, reason)

    def rollback_skill(self, skill_id: str, version: int | None = None) -> dict:
        return self.registry.rollback(skill_id, version)
