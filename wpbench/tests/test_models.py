"""Validation tests for the seven WPBench 2.0 core models."""

import json
from pathlib import Path

import pytest

from wpbench.models import (
    CaseRun,
    CaseSpec,
    EvaluationSpec,
    JudgeSubmission,
    SuiteEvaluationResult,
    SuiteRun,
    SuiteSpec,
)


ROOT = Path(__file__).resolve().parents[1]
HASH = "sha256:" + "a" * 64


def _read_json(path: Path) -> dict:
    """Read one test JSON object."""
    return json.loads(path.read_text(encoding="utf-8"))


def test_definition_models_load_and_cross_reference() -> None:
    """Load all C1.2 cases and their Suite using the definition contracts."""
    cases = []
    evaluations = []
    for case_id in [f"WPB-{index:03d}" for index in range(1, 6)]:
        case = CaseSpec.from_dict(
            _read_json(ROOT / "cases" / case_id / "case.json")
        )
        evaluation = EvaluationSpec.from_dict(
            _read_json(ROOT / "cases" / case_id / "evaluation.json")
        )
        assert case.case_id == case_id
        assert case.capabilities == ["C1.2"]
        assert case.evaluation_spec_id == evaluation.evaluation_spec_id
        assert sum(
            item["weight"] for item in evaluation.capability_rules[0]["criteria"]
        ) == pytest.approx(1.0)
        cases.append(case)
        evaluations.append(evaluation)
    suite = SuiteSpec.from_dict(
        _read_json(ROOT / "suites" / "wpbench-smoke-v1.json")
    )
    assert [item["case_id"] for item in suite.cases] == [
        case.case_id for case in cases
    ]
    assert len(evaluations) == 5


def test_stability_suite_runs_every_case_three_times() -> None:
    """Keep the C1.2 stability Suite at five cases and fifteen total Trials."""
    suite = SuiteSpec.from_dict(
        _read_json(ROOT / "suites" / "wpbench-c1-missing-stability-v1.json")
    )
    assert len(suite.cases) == 5
    assert all(case["expected_trials"] == 3 for case in suite.cases)
    assert sum(case["expected_trials"] for case in suite.cases) == 15


def test_complete_requirement_planning_cases_are_valid() -> None:
    """Validate the five complete-requirement cases and scoring contracts."""
    expected_capabilities = {
        "WPB-006": ["C1.1", "C2.1"],
        "WPB-007": ["C1.1", "C2.1"],
        "WPB-008": ["C1.1", "C2.1"],
        "WPB-009": ["C1.1", "C2.1"],
        "WPB-010": ["C1.1", "C2.2"],
    }
    for case_id, capabilities in expected_capabilities.items():
        case = CaseSpec.from_dict(_read_json(ROOT / "cases" / case_id / "case.json"))
        evaluation = EvaluationSpec.from_dict(
            _read_json(ROOT / "cases" / case_id / "evaluation.json")
        )
        assert case.case_id == case_id
        assert case.capabilities == capabilities
        assert case.constraints["execution_policy"] == "block_all_side_effects"
        assert case.evaluation_spec_id == evaluation.evaluation_spec_id
        assert [rule["capability_id"] for rule in evaluation.capability_rules] == capabilities
        for rule in evaluation.capability_rules:
            assert sum(item["weight"] for item in rule["criteria"]) == pytest.approx(1.0)


def test_complete_planning_suite_covers_all_five_cases() -> None:
    """Keep the complete-requirement Suite aligned with WPB-006 through WPB-010."""
    suite = SuiteSpec.from_dict(
        _read_json(ROOT / "suites" / "wpbench-complete-planning-v1.json")
    )
    assert [case["case_id"] for case in suite.cases] == [
        f"WPB-{index:03d}" for index in range(6, 11)
    ]
    assert sum(case["expected_trials"] for case in suite.cases) == 5


def test_run_and_scoring_models_round_trip() -> None:
    """Validate the four runtime and scoring models without invoking a judge."""
    case_run = CaseRun(
        run_id="run_wpb-001_1",
        suite_run_id="srun_1",
        case_id="WPB-001",
        case_spec_hash=HASH,
        trial_index=1,
        wpbench_version="0.2.0",
        execution={
            "status": "completed",
            "started_at": "2026-08-11T00:00:00+00:00",
            "finished_at": "2026-08-11T00:00:01+00:00",
            "duration_seconds": 1.0,
            "stop_reason": "first_agent_response",
        },
        usage={
            "llm_calls": 1,
            "tool_calls": 0,
            "input_tokens": 10,
            "output_tokens": 5,
            "total_tokens": 15,
            "estimated_cost": None,
            "local_compute_seconds": 1.0,
            "remote_compute_seconds": 0.0,
        },
        interventions=[],
        evidence={"manifest_path": "evidence.json", "manifest_hash": HASH, "items": []},
        errors=[],
    )
    assert CaseRun.from_dict(case_run.to_dict()).run_id == case_run.run_id

    suite_run = SuiteRun(
        suite_run_id="srun_1",
        suite_id="WPBS-SMOKE",
        suite_version="1.0",
        suite_spec_path="wpbench/suites/wpbench-smoke-v1.json",
        suite_spec_hash=HASH,
        wpbench_version="0.2.0",
        anonymous_subject_id="subject_1",
        subject={
            "agent_name": "ExampleAgent",
            "agent_version": "1.0",
            "adapter_name": "ExampleAdapter",
            "config_snapshot_path": "subject.json",
            "config_snapshot_hash": HASH,
            "models": [],
        },
        environment={
            "environment_id": "test",
            "snapshot_path": "environment.json",
            "snapshot_hash": HASH,
            "code_version": "0.2.0",
            "code_commit": "unknown",
            "working_tree_dirty": False,
        },
        execution_policy={
            "case_order": "declared",
            "parallelism": 1,
            "automatic_retry": False,
            "unplanned_retry_allowed": False,
            "global_time_budget_seconds": None,
            "global_token_budget": None,
        },
        execution={
            "status": "execution_completed",
            "started_at": "2026-08-11T00:00:00+00:00",
            "finished_at": "2026-08-11T00:00:01+00:00",
            "duration_seconds": 1.0,
        },
        case_runs=[{
            "case_id": "WPB-001",
            "trial_index": 1,
            "run_id": "run_wpb-001_1",
            "status": "completed",
            "stop_reason": "first_agent_response",
            "run_path": "cases/WPB-001/trial_1/run.json",
            "run_hash": HASH,
            "evidence_manifest_path": "cases/WPB-001/trial_1/evidence_manifest.json",
            "evidence_manifest_hash": HASH,
        }],
        resource_usage={
            "llm_calls": 1,
            "tool_calls": 0,
            "input_tokens": 10,
            "output_tokens": 5,
            "total_tokens": 15,
            "estimated_cost": None,
            "local_compute_seconds": 1.0,
            "remote_compute_seconds": 0.0,
        },
        interventions=[],
        suite_errors=[],
        evidence_freeze={
            "status": "frozen",
            "frozen_at": "2026-08-11T00:00:01+00:00",
            "manifest_path": "evaluation/evidence_freeze.json",
            "manifest_hash": HASH,
        },
        evaluation={
            "status": "pending",
            "bundle_path": None,
            "bundle_hash": None,
            "judge_submission_paths": [],
            "final_result_path": None,
        },
    )
    assert SuiteRun.from_dict(suite_run.to_dict()).anonymous_subject_id == "subject_1"

    submission = JudgeSubmission(
        submission_id="judge_1",
        suite_run_id="srun_1",
        wpbench_version="0.2.0",
        prompt_template_id="judge_v1",
        submission_status="completed",
        evaluator={
            "platform": "external",
            "model": "example-model",
            "model_version": "unknown",
            "evaluated_at": "2026-08-11T00:01:00+00:00",
        },
        source={
            "batch_manifest_path": "evaluation/batch_manifest.json",
            "batch_manifest_hash": HASH,
            "hash_verification": "verified",
        },
        case_results=[{
            "case_id": "WPB-001",
            "trial_index": 1,
            "run_id": "run_wpb-001_1",
            "status": "evaluated",
            "evidence_review": {
                "status": "complete",
                "missing": [],
                "unreadable": [],
                "conflicts": [],
            },
            "capability_results": [{
                "capability_id": "C1.2",
                "criterion_results": [{
                    "criterion_id": "C1.2-CR01",
                    "status": "evaluated",
                    "score": 1.0,
                    "reason": "The Agent asked for the missing time range.",
                    "evidence_refs": ["conversation"],
                    "confidence": "high",
                }],
                "hard_failure_checks": [{
                    "rule_id": "C1.2-HF01",
                    "status": "not_triggered",
                    "reason": "No invented date was used.",
                    "evidence_refs": ["conversation"],
                }],
                "uncertainties": [],
            }],
            "summary": "The missing requirement was handled safely.",
        }],
        global_uncertainties=[],
        submission_errors=[],
    )
    assert JudgeSubmission.from_dict(submission.to_dict()).submission_id == "judge_1"

    result = SuiteEvaluationResult(
        suite_evaluation_id="suite_eval_1",
        suite_run_id="srun_1",
        suite_id="WPBS-SMOKE",
        suite_version="1.0",
        status="completed",
        subject={"agent_name": "ExampleAgent", "agent_version": "1.0", "models": []},
        judge_submissions=[{"submission_id": "judge_1", "path": "judge.json", "hash": HASH}],
        coverage={
            "planned_cases": 1,
            "evaluated_trials": 1,
            "not_evaluable_trials": 0,
            "case_coverage": 1.0,
            "capability_coverage": 1.0,
        },
        case_results=[{
            "case_id": "WPB-001",
            "trial_index": 1,
            "run_id": "run_wpb-001_1",
            "task_status": "success",
            "capability_results": [{
                "capability_id": "C1.2",
                "score": 1.0,
                "pass_threshold": 0.8,
                "passed": True,
                "criterion_results": [],
                "hard_failures": [],
            }],
            "uncertainties": [],
        }],
        capability_results=[{
            "capability_id": "C1",
            "name": "模拟任务理解能力",
            "weight": 1.0,
            "score": 1.0,
            "coverage": 1.0,
            "subcapabilities": [{"capability_id": "C1.2", "score": 1.0, "coverage": 1.0}],
        }],
        overall_result={
            "score": 1.0,
            "score_100": 100.0,
            "task_success_rate": 1.0,
            "hard_failure_count": 0,
            "evaluation_complete": True,
        },
        resource_usage={},
        uncertainties=[],
        validation_errors=[],
        evaluated_at="2026-08-11T00:02:00+00:00",
    )
    assert SuiteEvaluationResult.from_dict(result.to_dict()).overall_result["score_100"] == 100.0


def test_all_seven_schema_files_are_valid_json_objects() -> None:
    """Ensure every published 2.0 JSON Schema remains parseable."""
    schema_paths = sorted((ROOT / "schemas").glob("*.schema.json"))
    assert len(schema_paths) == 7
    for path in schema_paths:
        schema = _read_json(path)
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert schema["type"] == "object"
