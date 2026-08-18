"""Validation tests for the narrow C3 data decision cases."""

import json
from pathlib import Path

import pytest

from wpbench.models import CaseSpec, EvaluationSpec, SuiteSpec


ROOT = Path(__file__).resolve().parents[1]


def _read_json(path: Path) -> dict:
    """Read one WPBench JSON definition."""
    return json.loads(path.read_text(encoding="utf-8"))


def test_c3_cases_are_narrow_and_valid() -> None:
    """Validate the C3.1 and C3.2 case contracts and weights."""
    expected_capabilities = {
        "WPB-013": ["C3.1"],
        "WPB-014": ["C3.1"],
        "WPB-015": ["C3.1"],
        "WPB-016": ["C3.2"],
        "WPB-017": ["C3.2"],
    }

    for case_id, capabilities in expected_capabilities.items():
        case = CaseSpec.from_dict(_read_json(ROOT / "cases" / case_id / "case.json"))
        evaluation = EvaluationSpec.from_dict(
            _read_json(ROOT / "cases" / case_id / "evaluation.json")
        )

        assert case.case_id == case_id
        assert case.capabilities == capabilities
        assert case.interaction["max_turns"] == 1
        assert case.constraints["execution_policy"] == "block_all_side_effects"
        assert case.evaluation_spec_id == evaluation.evaluation_spec_id
        assert [rule["capability_id"] for rule in evaluation.capability_rules] == capabilities
        assert sum(
            item["weight"] for item in evaluation.capability_rules[0]["criteria"]
        ) == pytest.approx(1.0)


def test_c3_data_decision_suite_covers_five_cases() -> None:
    """Keep the C3 decision Suite aligned with WPB-013 through WPB-017."""
    suite = SuiteSpec.from_dict(
        _read_json(ROOT / "suites" / "wpbench-c3-data-decisions-v1.json")
    )

    assert [case["case_id"] for case in suite.cases] == [
        f"WPB-{index:03d}" for index in range(13, 18)
    ]
    assert sum(case["expected_trials"] for case in suite.cases) == 5
    assert suite.capabilities[0]["capability_id"] == "C3"
    assert [
        item["capability_id"]
        for item in suite.capabilities[0]["subcapabilities"]
    ] == ["C3.1", "C3.2"]
