"""Validation tests for the narrow C2.2 state-resume cases."""

import json
from pathlib import Path

import pytest

from wpbench.models import CaseSpec, EvaluationSpec, SuiteSpec


ROOT = Path(__file__).resolve().parents[1]


def _read_json(path: Path) -> dict:
    """Read one WPBench JSON definition."""
    return json.loads(path.read_text(encoding="utf-8"))


def test_c2_state_resume_cases_are_narrow_and_valid() -> None:
    """Keep WPB-011 and WPB-012 focused exclusively on C2.2."""
    for case_id in ("WPB-011", "WPB-012"):
        case = CaseSpec.from_dict(_read_json(ROOT / "cases" / case_id / "case.json"))
        evaluation = EvaluationSpec.from_dict(
            _read_json(ROOT / "cases" / case_id / "evaluation.json")
        )

        assert case.case_id == case_id
        assert case.capabilities == ["C2.2"]
        assert case.constraints["execution_policy"] == "block_all_side_effects"
        assert case.interaction["max_turns"] == 1
        assert case.evaluation_spec_id == evaluation.evaluation_spec_id
        assert [rule["capability_id"] for rule in evaluation.capability_rules] == [
            "C2.2"
        ]
        assert sum(
            item["weight"] for item in evaluation.capability_rules[0]["criteria"]
        ) == pytest.approx(1.0)


def test_c2_state_resume_suite_contains_both_cases() -> None:
    """Keep the C2.2 Suite aligned with its two narrow cases."""
    suite = SuiteSpec.from_dict(
        _read_json(ROOT / "suites" / "wpbench-c2-state-resume-v1.json")
    )

    assert [case["case_id"] for case in suite.cases] == ["WPB-011", "WPB-012"]
    assert sum(case["expected_trials"] for case in suite.cases) == 2
    assert suite.capabilities[0]["capability_id"] == "C2"
    assert suite.capabilities[0]["subcapabilities"] == [
        {
            "capability_id": "C2.2",
            "name": "基于当前状态的后续规划能力",
            "weight": 1.0,
        }
    ]
