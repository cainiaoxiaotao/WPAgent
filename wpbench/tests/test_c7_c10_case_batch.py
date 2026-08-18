"""Contract tests for the WPB-038 through WPB-053 benchmark batch."""

import json
from pathlib import Path

import pytest

from wpbench.fixtures import resolve_fixture_context
from wpbench.models import CaseSpec, EvaluationSpec, SuiteSpec


ROOT = Path(__file__).resolve().parents[1]


def _read_json(path: Path) -> dict:
    """Read one WPBench JSON definition."""
    return json.loads(path.read_text(encoding="utf-8"))


def _expected_capability(case_number: int) -> str:
    """Return the intended second-level capability for one case."""
    parent = 7 + ((case_number - 38) // 4)
    child = 1 if (case_number - 38) % 4 < 2 else 2
    return f"C{parent}.{child}"


def test_c7_c10_case_definitions_are_valid() -> None:
    """Validate case contracts, evaluation weights, and fixture references."""
    for case_number in range(38, 54):
        case_id = f"WPB-{case_number:03d}"
        expected_capability = _expected_capability(case_number)
        case = CaseSpec.from_dict(_read_json(ROOT / "cases" / case_id / "case.json"))
        evaluation = EvaluationSpec.from_dict(
            _read_json(ROOT / "cases" / case_id / "evaluation.json")
        )

        assert case.case_id == case_id
        assert case.capabilities == [expected_capability]
        assert case.evaluation_spec_id == evaluation.evaluation_spec_id
        assert [rule["capability_id"] for rule in evaluation.capability_rules] == [
            expected_capability
        ]
        assert sum(
            criterion["weight"]
            for criterion in evaluation.capability_rules[0]["criteria"]
        ) == pytest.approx(1.0)
        assert case.constraints["execution_policy"] == "block_all_side_effects"
        assert case.constraints["network_access"] is False
        assert case.constraints["remote_execution"] is False
        context = resolve_fixture_context(case.initial_state)
        assert context is not None
        assert context["environment"]["fixture_id"] == case.initial_state["environment_id"]


@pytest.mark.parametrize(
    ("suite_file", "first_case", "last_case", "parent_capability"),
    [
        ("wpbench-c7-diagnosis-recovery-v1.json", 38, 41, "C7"),
        ("wpbench-c8-traceability-reproducibility-v1.json", 42, 45, "C8"),
        ("wpbench-c9-optimization-v1.json", 46, 49, "C9"),
        ("wpbench-c10-experience-v1.json", 50, 53, "C10"),
    ],
)
def test_c7_c10_suites_cover_declared_ranges(
    suite_file: str,
    first_case: int,
    last_case: int,
    parent_capability: str,
) -> None:
    """Keep each capability Suite aligned with its four-case range."""
    suite = SuiteSpec.from_dict(_read_json(ROOT / "suites" / suite_file))

    assert suite.capabilities[0]["capability_id"] == parent_capability
    assert [item["case_id"] for item in suite.cases] == [
        f"WPB-{case_number:03d}"
        for case_number in range(first_case, last_case + 1)
    ]


def test_c7_c10_batch_is_offline_and_dialogue_only() -> None:
    """Guard the deferred batch from accidentally consuming remote resources."""
    for case_number in range(38, 54):
        case_id = f"WPB-{case_number:03d}"
        case = CaseSpec.from_dict(_read_json(ROOT / "cases" / case_id / "case.json"))

        assert case.constraints["execution_policy"] == "block_all_side_effects"
        assert not case.constraints["network_access"]
        assert not case.constraints["remote_execution"]
        assert "artifact_manifest" not in {
            item["evidence_id"] for item in case.evidence_requirements
        }
