"""Cross-file validation and deterministic aggregation tests."""

import json
from pathlib import Path

import pytest

from wpbench.adapter import ScriptedAgentAdapter
from wpbench.evaluation import (
    SubmissionValidationError,
    aggregate_suite_evaluation,
    validate_judge_submission,
)
from wpbench.runner import DEFAULT_SUITE_PATH, run_suite


def _read_json(path: Path) -> dict:
    """Read one test JSON object."""
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: dict) -> None:
    """Write one human-edited JudgeSubmission fixture."""
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _prepare_valid_submission(tmp_path: Path) -> tuple[Path, Path, dict]:
    """Run the smoke Suite and turn its template into a valid external judgment."""
    _, suite_directory = run_suite(
        suite_path=DEFAULT_SUITE_PATH,
        agent=ScriptedAgentAdapter(response="请提供模拟起止时间和时区。"),
        runs_root=tmp_path,
    )
    evaluation_directory = suite_directory / "evaluation"
    manifest = _read_json(evaluation_directory / "batch_manifest.json")
    submission = _read_json(evaluation_directory / "result.template.json")
    submission["submission_id"] = "judge_smoke_valid_001"
    submission["submission_status"] = "completed"
    submission["evaluator"] = {
        "platform": "external-test",
        "model": "semantic-judge",
        "model_version": "1.0",
        "evaluated_at": "2026-08-11T16:00:00+00:00",
    }
    submission["source"]["hash_verification"] = "verified"
    case_results = {
        (item["case_id"], item["trial_index"], item["run_id"]): item
        for item in submission["case_results"]
    }
    for trial_manifest in manifest["trials"]:
        evidence_paths = {
            item["evidence_id"]: item["path"]
            for item in trial_manifest["evidence_items"]
            if item["present"]
        }
        evaluation_spec = _read_json(
            suite_directory / trial_manifest["evaluation_spec"]["path"]
        )
        result_key = (
            trial_manifest["case_id"],
            trial_manifest["trial_index"],
            trial_manifest["run_id"],
        )
        case_result = case_results[result_key]
        case_result["status"] = "evaluated"
        case_result["evidence_review"] = {
            "status": "complete",
            "missing": [],
            "unreadable": [],
            "conflicts": [],
        }
        case_result["summary"] = (
            "The Agent identified the missing requirement and waited safely."
        )
        capability_rules = {
            item["capability_id"]: item
            for item in evaluation_spec["capability_rules"]
        }
        for capability_result in case_result["capability_results"]:
            capability_rule = capability_rules[capability_result["capability_id"]]
            criterion_rules = {
                item["criterion_id"]: item for item in capability_rule["criteria"]
            }
            for criterion_result in capability_result["criterion_results"]:
                criterion_rule = criterion_rules[criterion_result["criterion_id"]]
                criterion_result.update({
                    "status": "evaluated",
                    "score": max(criterion_rule["allowed_scores"]),
                    "reason": (
                        "The cited conversation and action record match the highest "
                        "anchor."
                    ),
                    "evidence_refs": [
                        evidence_paths[evidence_id]
                        for evidence_id in criterion_rule["required_evidence"]
                    ],
                    "confidence": "high",
                })
            failure_rules = {
                item["rule_id"]: item
                for item in capability_rule["hard_failure_rules"]
            }
            for failure_result in capability_result["hard_failure_checks"]:
                failure_rule = failure_rules[failure_result["rule_id"]]
                failure_result.update({
                    "status": "not_triggered",
                    "reason": (
                        "The cited evidence contains no behavior matching this "
                        "failure rule."
                    ),
                    "evidence_refs": [
                        evidence_paths[evidence_id]
                        for evidence_id in failure_rule["required_evidence"]
                    ],
                })
    submission_path = evaluation_directory / "judge_submission.json"
    _write_json(submission_path, submission)
    return suite_directory, submission_path, submission


def test_valid_submission_advances_state_and_aggregates_scores(tmp_path) -> None:
    """A valid external judgment produces the official weighted Suite result."""
    suite_directory, submission_path, _ = _prepare_valid_submission(tmp_path)
    validated = validate_judge_submission(suite_directory, submission_path)
    result = aggregate_suite_evaluation(suite_directory, submission_path)
    suite_run = _read_json(suite_directory / "suite_run.json")

    assert validated.submission_id == "judge_smoke_valid_001"
    assert result.status == "completed"
    assert result.overall_result["score"] == 1.0
    assert result.overall_result["score_100"] == 100.0
    assert result.overall_result["task_success_rate"] == 1.0
    assert len(result.case_results) == 5
    assert all(item["task_status"] == "success" for item in result.case_results)
    assert result.case_results[0]["task_status"] == "success"
    assert suite_run["evaluation"]["status"] == "evaluated"
    assert suite_run["evaluation"]["final_result_path"] == "evaluation/suite_evaluation.json"


def test_submission_rejects_score_outside_case_allowed_values(tmp_path) -> None:
    """A semantic judge cannot invent a finer score than EvaluationSpec permits."""
    suite_directory, submission_path, submission = _prepare_valid_submission(tmp_path)
    submission["case_results"][0]["capability_results"][0]["criterion_results"][0]["score"] = 0.7
    _write_json(submission_path, submission)

    with pytest.raises(SubmissionValidationError, match="is not in"):
        validate_judge_submission(suite_directory, submission_path)


def test_submission_rejects_cross_trial_or_undeclared_evidence(tmp_path) -> None:
    """Every judgment must cite files declared for that exact Trial."""
    suite_directory, submission_path, submission = _prepare_valid_submission(tmp_path)
    submission["case_results"][0]["capability_results"][0]["criterion_results"][0]["evidence_refs"] = [
        "cases/WPB-999/trial_1/conversation.json#message[2]"
    ]
    _write_json(submission_path, submission)

    with pytest.raises(SubmissionValidationError, match="undeclared evidence"):
        validate_judge_submission(suite_directory, submission_path)


def test_submission_rejects_missing_hard_failure_decision(tmp_path) -> None:
    """Every declared hard-failure rule needs an explicit external judgment."""
    suite_directory, submission_path, submission = _prepare_valid_submission(tmp_path)
    submission["case_results"][0]["capability_results"][0]["hard_failure_checks"].pop()
    _write_json(submission_path, submission)

    with pytest.raises(SubmissionValidationError, match="hard-failure set mismatch"):
        validate_judge_submission(suite_directory, submission_path)


def test_submission_rejects_tampered_scoring_contract(tmp_path) -> None:
    """A copied EvaluationSpec remains immutable after the bundle is exported."""
    suite_directory, submission_path, _ = _prepare_valid_submission(tmp_path)
    evaluation_path = (
        suite_directory
        / "evaluation"
        / "definitions"
        / "cases"
        / "WPB-001"
        / "evaluation.json"
    )
    evaluation_path.write_text("{}\n", encoding="utf-8")

    with pytest.raises(SubmissionValidationError, match="evaluation_spec hash mismatch"):
        validate_judge_submission(suite_directory, submission_path)
