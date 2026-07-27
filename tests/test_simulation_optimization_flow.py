"""Simulation optimization workflow skeleton tests."""

from __future__ import annotations

import json
from pathlib import Path

from app.capabilities.simulation_planning.workflow_templates import (
    build_plan_from_template,
)
from app.skills.loader import SkillLoader
from agent.tools import get_tool_names_for_groups


_ROOT = Path(__file__).parents[1]
_OPTIMIZATION_SKILL = _ROOT / "skills" / "simulation-optimization"


def _stages(template_name: str) -> list[str]:
    """Return ordered stage names for one high-level workflow template."""
    return [item["title"] for item in build_plan_from_template(template_name)]


def test_standard_workflows_route_validation_to_optimization():
    """WRF and PALM workflows review results before final reporting."""
    for template_name, validation_stage in (
        ("wrf", "wrf-output-validation"),
        ("palm", "palm-output-validation"),
        ("wrf_to_palm", "palm-output-validation"),
    ):
        stages = _stages(template_name)
        assert stages.index("simulation-optimization") == (
            stages.index(validation_stage) + 1
        )
        assert stages.index("simulation-optimization") < stages.index(
            "visualization-and-reporting"
        )


def test_optimization_template_and_skill_are_discoverable():
    """Existing-result optimization can start directly from its own template."""
    assert _stages("optimization") == ["simulation-optimization"]
    document = SkillLoader().load_skill("simulation-optimization")
    assert document.metadata["requires_skills"] == ["lifecycle-management"]
    assert "建立评价合同" in document.content
    assert "execute_python" in get_tool_names_for_groups(
        document.metadata["tool_groups"]
    )
    assert "execution" in document.metadata["tool_groups"]
    assert "optimization_evidence.json" in document.content
    assert "validate_optimization_bundle.py" in document.content
    assert "invalid_experiment" in document.content


def test_optimization_skill_lists_every_progressive_reference():
    """The main Skill must expose every detailed phase by hyperlink."""
    content = SkillLoader().load_skill("simulation-optimization").content
    for reference in (
        "references/data-contracts.md",
        "references/scenario-review.md",
        "references/supplementary-validation.md",
        "references/optimization-decision.md",
        "references/iteration-and-comparison.md",
        "references/lifecycle-integration.md",
    ):
        assert reference in content


def test_optimization_skill_preserves_runtime_identity_and_user_authority():
    """The Skill must not invent work IDs or treat comparison as acceptance."""
    content = SkillLoader().load_skill("simulation-optimization").content

    assert "SimulationCase/work/{agent_run_id}/optimization/" in content
    assert "原样使用" in content
    assert "不得构造 Message ID" in content
    assert "不等于用户接受 Candidate" in content
    assert "不要使用 `read_file` 把脚本全文放入 LLM 上下文" in content


def test_optimization_json_templates_are_valid_and_linked():
    """The Skill exposes valid JSON skeletons for brittle decision files."""
    content = SkillLoader().load_skill("simulation-optimization").content
    template_names = (
        "experiment_plan.json",
        "optimization_decision.json",
    )
    for template_name in template_names:
        relative = f"templates/{template_name}"
        assert relative in content
        template_path = _OPTIMIZATION_SKILL / relative
        payload = json.loads(template_path.read_text(encoding="utf-8"))
        assert payload["schema_version"] == "1.0"
        assert any(
            "__" in str(value)
            for value in json.dumps(payload, ensure_ascii=False).split('"')
        )

    plan = json.loads(
        (_OPTIMIZATION_SKILL / "templates" / "experiment_plan.json").read_text(
            encoding="utf-8",
        )
    )
    assert set(plan["baseline"]) >= {"run_id", "config_version_id"}
    assert set(plan["candidate"]) >= {"run_id", "config_version_id"}
    assert plan["user_confirmation"]["scope"] == "candidate_execution"
    assert plan["user_confirmation"]["action"] == "run_candidate"

    decision = json.loads(
        (
            _OPTIMIZATION_SKILL / "templates" / "optimization_decision.json"
        ).read_text(encoding="utf-8")
    )
    assert decision["decision_basis"] == (
        "__candidate_comparison_or_baseline_review__"
    )
    assert decision["user_confirmation"]["scope"] == "optimization_decision"
    assert decision["user_confirmation_required"] is False
