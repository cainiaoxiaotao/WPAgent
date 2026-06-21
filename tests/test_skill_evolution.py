import json

import pytest

from agent.evolution.controller import EvolutionController
from agent.evolution.evaluator import EvolutionEvaluator
from agent.evolution.skill_registry import SkillRegistry


def _write_dataset(path):
    path.write_text(json.dumps({
        "cases": [
            {
                "id": "valid",
                "expected_valid": True,
                "params": {
                    "max_dom": 1,
                    "dx": [9000],
                    "dy": [9000],
                    "e_we": [61],
                    "e_sn": [61],
                    "parent_grid_ratio": [1],
                    "i_parent_start": [1],
                    "j_parent_start": [1],
                    "time_step": 36,
                    "bl_pbl_physics": [2],
                    "sf_sfclay_physics": [2],
                    "sf_surface_physics": [2],
                    "sf_urban_physics": [0],
                    "cu_physics": [1]
                }
            }
        ]
    }), encoding="utf-8")


def test_candidate_requires_evidence_and_is_published_only_after_eval(tmp_path):
    knowledge = tmp_path / "knowledge"
    dataset = tmp_path / "dataset.json"
    _write_dataset(dataset)
    registry = SkillRegistry(knowledge)
    controller = EvolutionController(
        registry=registry,
        evaluator=EvolutionEvaluator(dataset),
    )

    candidate = registry.create_candidate(
        title="Stable timestep",
        summary="Use a conservative timestep for this grid.",
        conditions={"max_dom": 1},
        recommended_params={"time_step": 36},
        evidence=["trace:p/run-1"],
    )
    report = controller.evaluate_candidate(candidate["id"])
    assert report["passed"] is True

    skill = controller.publish_candidate(candidate["id"])
    assert skill["status"] == "published"
    assert skill["version"] == 1
    assert registry.match({"max_dom": 1})[0]["id"] == skill["id"]


def test_candidate_without_evidence_fails_gate(tmp_path):
    knowledge = tmp_path / "knowledge"
    dataset = tmp_path / "dataset.json"
    _write_dataset(dataset)
    registry = SkillRegistry(knowledge)
    controller = EvolutionController(registry, EvolutionEvaluator(dataset))
    candidate = registry.create_candidate(
        title="Unverified",
        summary="No evidence",
        conditions={"max_dom": 1},
        recommended_params={"time_step": 36},
    )

    report = controller.evaluate_candidate(candidate["id"])
    assert report["passed"] is False
    assert report["has_evidence"] is False


def test_skill_rollback_restores_previous_version(tmp_path):
    knowledge = tmp_path / "knowledge"
    dataset = tmp_path / "dataset.json"
    _write_dataset(dataset)
    registry = SkillRegistry(knowledge)
    controller = EvolutionController(registry, EvolutionEvaluator(dataset))

    first = registry.create_candidate(
        title="v1",
        summary="first",
        conditions={"max_dom": 1},
        recommended_params={"time_step": 36},
        evidence=["trace:1"],
    )
    controller.evaluate_candidate(first["id"])
    skill_v1 = controller.publish_candidate(first["id"])

    second = registry.create_candidate(
        title="v2",
        summary="second",
        conditions={"max_dom": 1},
        recommended_params={"time_step": 30},
        evidence=["trace:2"],
    )
    second["skill_id"] = skill_v1["id"]
    registry.save_candidate(second)
    controller.evaluate_candidate(second["id"])
    skill_v2 = controller.publish_candidate(second["id"])
    assert skill_v2["version"] == 2

    rolled_back = controller.rollback_skill(skill_v1["id"], version=1)
    assert rolled_back["version"] == 1
    assert rolled_back["recommended_params"]["time_step"] == 36


def test_rejected_candidate_cannot_be_published_with_stale_evaluation(tmp_path):
    registry = SkillRegistry(tmp_path / "knowledge")
    candidate = registry.create_candidate(
        title="test",
        summary="test",
        conditions={"stage": "wrf", "max_dom": 1},
        recommended_params={"time_step": 36},
        evidence=["trace:test"],
    )
    candidate["status"] = "approved"
    candidate["evaluation"] = {"passed": True, "score": 1.0}
    registry.save_candidate(candidate)
    registry.reject_candidate(candidate["id"], "not suitable")

    with pytest.raises(ValueError, match="approved"):
        registry.publish_candidate(candidate["id"], candidate["evaluation"])


def test_rejected_candidate_cannot_be_re_evaluated(tmp_path):
    registry = SkillRegistry(tmp_path / "knowledge")
    controller = EvolutionController(registry, EvolutionEvaluator(tmp_path / "missing.json"))
    candidate = registry.create_candidate(
        title="test",
        summary="test",
        recommended_params={"time_step": 36},
        evidence=["trace:test"],
    )
    registry.reject_candidate(candidate["id"], "not suitable")

    with pytest.raises(ValueError, match="rejected"):
        controller.evaluate_candidate(candidate["id"])
