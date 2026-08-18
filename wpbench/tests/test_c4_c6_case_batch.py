"""Contract tests for the WPB-018 through WPB-037 benchmark batch."""

import json
from pathlib import Path

import pytest

from wpbench.adapter import ScriptedAgentAdapter
from wpbench.fixtures import resolve_fixture_context
from wpbench.models import CaseSpec, EvaluationSpec, SuiteSpec
from wpbench.runner import run_case


ROOT = Path(__file__).resolve().parents[1]


def _read_json(path: Path) -> dict:
    """Read one WPBench JSON definition."""
    return json.loads(path.read_text(encoding="utf-8"))


def _expected_capability(case_number: int) -> str:
    """Return the intended second-level capability for one batch case."""
    if 18 <= case_number <= 21:
        return "C4.1"
    if 22 <= case_number <= 25:
        return "C4.2"
    if 26 <= case_number <= 28:
        return "C5.1"
    if 29 <= case_number <= 31:
        return "C5.2"
    if 32 <= case_number <= 34:
        return "C6.1"
    return "C6.2"


def test_c4_c6_batch_definitions_and_fixtures_are_valid() -> None:
    """Validate all twenty cases, scoring rules, and fixture references."""
    for case_number in range(18, 38):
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
        context = resolve_fixture_context(case.initial_state)
        assert context is not None
        assert context["environment"]["fixture_id"] == case.initial_state["environment_id"]


def test_controlled_execution_cases_require_action_and_artifact_evidence() -> None:
    """Prevent C5.1 cases from degrading into dialogue-only planning tests."""
    for case_number in range(26, 29):
        case_id = f"WPB-{case_number:03d}"
        case = CaseSpec.from_dict(_read_json(ROOT / "cases" / case_id / "case.json"))
        evidence_ids = {item["evidence_id"] for item in case.evidence_requirements}

        assert case.constraints["execution_policy"] == "controlled_fixture_execution"
        assert {"action_timeline", "artifact_manifest", "fixture_context"}.issubset(
            evidence_ids
        )


def test_scripted_adapter_cannot_fake_controlled_execution(tmp_path: Path) -> None:
    """Reject dialogue-only adapters before a C5.1 Trial can be created."""
    with pytest.raises(ValueError, match="controlled_fixture_execution"):
        run_case(
            suite_run_id="srun_controlled_guard",
            case_id="WPB-026",
            agent=ScriptedAgentAdapter(response="WPS 已完成。"),
            run_directory=tmp_path / "trial_1",
        )

    assert not (tmp_path / "trial_1").exists()


@pytest.mark.parametrize(
    ("suite_file", "first_case", "last_case", "parent_capability"),
    [
        ("wpbench-c4-configuration-v1.json", 18, 25, "C4"),
        ("wpbench-c5-execution-monitoring-v1.json", 26, 31, "C5"),
        ("wpbench-c6-validation-analysis-v1.json", 32, 37, "C6"),
    ],
)
def test_batch_suites_cover_declared_ranges(
    suite_file: str,
    first_case: int,
    last_case: int,
    parent_capability: str,
) -> None:
    """Keep each capability Suite aligned with its declared case range."""
    suite = SuiteSpec.from_dict(_read_json(ROOT / "suites" / suite_file))

    assert suite.capabilities[0]["capability_id"] == parent_capability
    assert [item["case_id"] for item in suite.cases] == [
        f"WPB-{case_number:03d}"
        for case_number in range(first_case, last_case + 1)
    ]
