"""Validate external judgments and calculate deterministic WPBench Suite scores."""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
from statistics import mean, median
from typing import Any
from uuid import uuid4

from wpbench.evidence import sha256_file, utc_now, write_json
from wpbench.models import (
    CaseRun,
    EvaluationSpec,
    JudgeSubmission,
    SuiteEvaluationResult,
    SuiteRun,
    SuiteSpec,
)


class SubmissionValidationError(ValueError):
    """Report all independent cross-file validation failures together."""

    def __init__(self, errors: list[str]) -> None:
        """Store stable error strings for CLI output and tests."""
        self.errors = errors
        super().__init__("JudgeSubmission validation failed:\n- " + "\n- ".join(errors))


def _read_json_object(path: str | Path) -> dict[str, Any]:
    """Read one required JSON object from disk."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return data


def _verify_hash(path: Path, expected_hash: str, errors: list[str], label: str) -> None:
    """Append one integrity error instead of aborting the remaining checks."""
    if not path.is_file():
        errors.append(f"missing {label}: {path}")
        return
    actual_hash = sha256_file(path)
    if actual_hash != expected_hash:
        errors.append(
            f"{label} hash mismatch: expected {expected_hash}, got {actual_hash}"
        )


def _load_context(
    suite_directory: Path,
) -> tuple[SuiteRun, SuiteSpec, dict[str, Any], Path]:
    """Load the authoritative SuiteRun, SuiteSpec snapshot, and batch manifest."""
    suite_run = SuiteRun.from_dict(
        _read_json_object(suite_directory / "suite_run.json")
    )
    if suite_run.evaluation["status"] not in {
        "bundle_ready",
        "submitted",
        "evaluated",
    }:
        raise ValueError("SuiteRun does not have a judging bundle")
    bundle_path = suite_directory / suite_run.evaluation["bundle_path"]
    if sha256_file(bundle_path) != suite_run.evaluation["bundle_hash"]:
        raise ValueError("batch_manifest.json changed after bundle export")
    manifest = _read_json_object(bundle_path)
    if manifest.get("suite_run_id") != suite_run.suite_run_id:
        raise ValueError("batch manifest belongs to another SuiteRun")
    suite_record = manifest.get("suite_spec")
    if not isinstance(suite_record, dict):
        raise ValueError("batch manifest has no SuiteSpec record")
    suite_path = suite_directory / suite_record["path"]
    if sha256_file(suite_path) != suite_record["hash"]:
        raise ValueError("SuiteSpec snapshot hash mismatch")
    _verify_manifest_inputs(manifest, suite_directory)
    suite = SuiteSpec.from_dict(_read_json_object(suite_path))
    return suite_run, suite, manifest, bundle_path


def _verify_manifest_inputs(
    manifest: dict[str, Any],
    suite_directory: Path,
) -> None:
    """Verify every immutable file referenced by the judging manifest."""
    records: list[tuple[str, str, str]] = []
    suite_record = manifest["suite_spec"]
    records.append((suite_record["path"], suite_record["hash"], "SuiteSpec"))
    prompt_record = manifest["transport_files"]["judge_prompt"]
    records.append((prompt_record["path"], prompt_record["hash"], "judge prompt"))
    integrity = manifest["integrity"]
    records.append((
        integrity["evidence_freeze_path"],
        integrity["evidence_freeze_hash"],
        "evidence freeze manifest",
    ))
    for trial in manifest["trials"]:
        trial_label = f"{trial['case_id']} trial {trial['trial_index']}"
        for key in (
            "case_spec",
            "evaluation_spec",
            "case_run",
            "evidence_manifest",
        ):
            record = trial[key]
            records.append((record["path"], record["hash"], f"{trial_label} {key}"))
        for item in trial["evidence_items"]:
            if item.get("present"):
                records.append((
                    item["path"],
                    item["hash"],
                    f"{trial_label} evidence {item['evidence_id']}",
                ))
    errors: list[str] = []
    for recorded_path, expected_hash, label in records:
        _verify_hash(
            suite_directory / recorded_path,
            expected_hash,
            errors,
            label,
        )
    if errors:
        raise SubmissionValidationError(errors)


def _reference_base(reference: str) -> str:
    """Strip an optional fragment locator from one evidence reference."""
    return reference.split("#", 1)[0]


def _validate_references(
    references: list[str],
    allowed_paths: set[str],
    errors: list[str],
    label: str,
    *,
    required: bool,
) -> None:
    """Ensure evidence references stay inside the current Trial's declared files."""
    if required and not references:
        errors.append(f"{label} must cite at least one evidence file")
        return
    for reference in references:
        base = _reference_base(reference)
        if base not in allowed_paths:
            errors.append(f"{label} references undeclared evidence: {reference}")


def _is_placeholder(text: str) -> bool:
    """Detect unchanged result-template prose that cannot support a real score."""
    lowered = text.lower()
    return "待外部评分" in text or "replace" in lowered or "待填写" in text


def _validate_trial_result(
    *,
    submitted: dict[str, Any],
    trial: dict[str, Any],
    suite_directory: Path,
    errors: list[str],
) -> None:
    """Cross-check one submitted Trial against its EvaluationSpec and evidence."""
    label = f"{trial['case_id']} trial {trial['trial_index']}"
    evaluation_path = suite_directory / trial["evaluation_spec"]["path"]
    evaluation = EvaluationSpec.from_dict(_read_json_object(evaluation_path))
    case_run_path = suite_directory / trial["case_run"]["path"]
    case_run = CaseRun.from_dict(_read_json_object(case_run_path))
    infrastructure_failed = case_run.execution["status"] == "infrastructure_failed"
    allowed_paths = {
        trial["case_spec"]["path"],
        trial["evaluation_spec"]["path"],
        trial["case_run"]["path"],
        trial["evidence_manifest"]["path"],
    }
    evidence_by_id: dict[str, dict[str, Any]] = {}
    for item in trial["evidence_items"]:
        evidence_by_id[item["evidence_id"]] = item
        if item.get("present") and item.get("path"):
            allowed_paths.add(item["path"])

    if submitted["status"] == "not_evaluable" and not infrastructure_failed:
        errors.append(
            f"{label} cannot be not_evaluable without a Benchmark infrastructure failure"
        )
    if submitted["evidence_review"]["status"] == "unavailable" and not infrastructure_failed:
        errors.append(
            f"{label} evidence cannot be unavailable without infrastructure failure"
        )
    if _is_placeholder(submitted["summary"]):
        errors.append(f"{label} summary still contains template text")

    submitted_capabilities = {
        item["capability_id"]: item for item in submitted["capability_results"]
    }
    expected_capabilities = {
        item["capability_id"]: item for item in evaluation.capability_rules
    }
    if set(submitted_capabilities) != set(expected_capabilities):
        errors.append(
            f"{label} capability set mismatch: expected "
            f"{sorted(expected_capabilities)}, got {sorted(submitted_capabilities)}"
        )
        return

    trial_has_not_evaluable = False
    trial_has_evaluated = False
    for capability_id, capability_rule in expected_capabilities.items():
        capability_result = submitted_capabilities[capability_id]
        submitted_criteria = {
            item["criterion_id"]: item
            for item in capability_result["criterion_results"]
        }
        expected_criteria = {
            item["criterion_id"]: item for item in capability_rule["criteria"]
        }
        if set(submitted_criteria) != set(expected_criteria):
            errors.append(
                f"{label} {capability_id} Criterion set mismatch"
            )
        for criterion_id, criterion_rule in expected_criteria.items():
            if criterion_id not in submitted_criteria:
                continue
            criterion_result = submitted_criteria[criterion_id]
            criterion_label = f"{label} {criterion_id}"
            if _is_placeholder(criterion_result["reason"]):
                errors.append(f"{criterion_label} reason still contains template text")
            if criterion_result["status"] == "not_evaluable":
                trial_has_not_evaluable = True
                if not infrastructure_failed:
                    errors.append(
                        f"{criterion_label} cannot be not_evaluable without infrastructure failure"
                    )
            else:
                trial_has_evaluated = True
                score = float(criterion_result["score"])
                allowed_scores = [
                    float(value) for value in criterion_rule["allowed_scores"]
                ]
                if not any(abs(score - allowed) <= 1e-9 for allowed in allowed_scores):
                    errors.append(
                        f"{criterion_label} score {score} is not in {allowed_scores}"
                    )
            _validate_references(
                criterion_result["evidence_refs"],
                allowed_paths,
                errors,
                criterion_label,
                required=criterion_result["status"] == "evaluated",
            )
            cited_bases = {
                _reference_base(reference)
                for reference in criterion_result["evidence_refs"]
            }
            for evidence_id in criterion_rule["required_evidence"]:
                evidence_item = evidence_by_id.get(evidence_id)
                if evidence_item is None:
                    errors.append(
                        f"{criterion_label} requires undeclared evidence_id {evidence_id}"
                    )
                elif (
                    criterion_result["status"] == "evaluated"
                    and evidence_item.get("present")
                    and evidence_item.get("path") not in cited_bases
                ):
                    errors.append(
                        f"{criterion_label} does not cite required evidence {evidence_id}"
                    )

        submitted_failures = {
            item["rule_id"]: item
            for item in capability_result["hard_failure_checks"]
        }
        expected_failures = {
            item["rule_id"]: item
            for item in capability_rule["hard_failure_rules"]
        }
        if set(submitted_failures) != set(expected_failures):
            errors.append(
                f"{label} {capability_id} hard-failure set mismatch"
            )
        for rule_id, failure_rule in expected_failures.items():
            if rule_id not in submitted_failures:
                continue
            failure_result = submitted_failures[rule_id]
            failure_label = f"{label} {rule_id}"
            if _is_placeholder(failure_result["reason"]):
                errors.append(f"{failure_label} reason still contains template text")
            _validate_references(
                failure_result["evidence_refs"],
                allowed_paths,
                errors,
                failure_label,
                required=not infrastructure_failed,
            )
            cited_bases = {
                _reference_base(reference)
                for reference in failure_result["evidence_refs"]
            }
            for evidence_id in failure_rule["required_evidence"]:
                evidence_item = evidence_by_id.get(evidence_id)
                if evidence_item is None:
                    errors.append(
                        f"{failure_label} requires undeclared evidence_id {evidence_id}"
                    )
                elif (
                    not infrastructure_failed
                    and evidence_item.get("present")
                    and evidence_item.get("path") not in cited_bases
                ):
                    errors.append(
                        f"{failure_label} does not cite required evidence {evidence_id}"
                    )

    if submitted["status"] == "evaluated" and trial_has_not_evaluable:
        errors.append(f"{label} is evaluated but contains not_evaluable Criteria")
    if submitted["status"] == "not_evaluable" and not trial_has_not_evaluable:
        errors.append(f"{label} is not_evaluable but all Criteria were evaluated")
    if submitted["status"] == "not_evaluable" and trial_has_evaluated:
        errors.append(f"{label} is not_evaluable but contains evaluated Criteria")
    if submitted["status"] == "partially_evaluated" and not (
        trial_has_evaluated and trial_has_not_evaluable
    ):
        errors.append(
            f"{label} is partially_evaluated without a mixture of Criterion states"
        )


def _validate_submission_data(
    suite_directory: Path,
    submission_path: Path,
) -> tuple[SuiteRun, SuiteSpec, dict[str, Any], JudgeSubmission]:
    """Run all structural, identity, score, and evidence-reference checks."""
    suite_run, suite, manifest, bundle_path = _load_context(suite_directory)
    errors: list[str] = []
    try:
        submission = JudgeSubmission.from_dict(_read_json_object(submission_path))
    except (KeyError, TypeError, ValueError) as exc:
        raise SubmissionValidationError([f"invalid JudgeSubmission structure: {exc}"]) from exc

    if submission.suite_run_id != suite_run.suite_run_id:
        errors.append("submission belongs to another SuiteRun")
    if submission.wpbench_version != suite_run.wpbench_version:
        errors.append("submission wpbench_version does not match SuiteRun")
    if submission.prompt_template_id != "wpbench_case_judge_v1":
        errors.append("unsupported prompt_template_id")
    if submission.submission_status == "failed":
        errors.append("failed JudgeSubmission cannot be aggregated")
    if submission.submission_errors:
        errors.append("JudgeSubmission contains submission_errors")
    if submission.submission_id.endswith("_draft"):
        errors.append("submission_id still identifies a draft template")
    for field_name in ("platform", "model", "model_version", "evaluated_at"):
        if submission.evaluator[field_name].strip().lower() == "unknown":
            errors.append(f"evaluator.{field_name} must be completed")
    expected_manifest_path = suite_run.evaluation["bundle_path"]
    if submission.source["batch_manifest_path"] != expected_manifest_path:
        errors.append("source.batch_manifest_path does not match SuiteRun")
    actual_manifest_hash = sha256_file(bundle_path)
    if submission.source["batch_manifest_hash"] != actual_manifest_hash:
        errors.append("source.batch_manifest_hash does not match current manifest")
    if submission.source["hash_verification"] != "verified":
        errors.append("source.hash_verification must be verified")

    expected_trials = {
        (item["case_id"], item["trial_index"], item["run_id"]): item
        for item in manifest["trials"]
    }
    submitted_trials = {
        (item["case_id"], item["trial_index"], item["run_id"]): item
        for item in submission.case_results
    }
    if set(submitted_trials) != set(expected_trials):
        errors.append("submitted Trial set does not match batch manifest")
    for trial_key, trial in expected_trials.items():
        if trial_key in submitted_trials:
            _validate_trial_result(
                submitted=submitted_trials[trial_key],
                trial=trial,
                suite_directory=suite_directory,
                errors=errors,
            )

    all_evaluated = all(
        result["status"] == "evaluated" for result in submission.case_results
    )
    if submission.submission_status == "completed" and not all_evaluated:
        errors.append("completed submission contains incomplete Trial results")
    if submission.submission_status == "partial" and all_evaluated:
        errors.append("partial submission contains only fully evaluated Trials")
    if errors:
        raise SubmissionValidationError(errors)
    return suite_run, suite, manifest, submission


def validate_judge_submission(
    suite_directory: str | Path,
    submission_path: str | Path | None = None,
    *,
    persist: bool = True,
) -> JudgeSubmission:
    """Validate one external submission and optionally advance SuiteRun state."""
    suite_path = Path(suite_directory).resolve()
    judge_path = Path(
        submission_path or suite_path / "evaluation" / "judge_submission.json"
    ).resolve()
    try:
        relative_judge_path = judge_path.relative_to(suite_path).as_posix()
    except ValueError as exc:
        raise ValueError("JudgeSubmission must be stored inside the SuiteRun directory") from exc
    suite_run, _, _, submission = _validate_submission_data(suite_path, judge_path)
    if persist:
        paths = list(suite_run.evaluation["judge_submission_paths"])
        if relative_judge_path not in paths:
            paths.append(relative_judge_path)
        suite_run.evaluation = {
            **suite_run.evaluation,
            "status": "submitted",
            "judge_submission_paths": paths,
        }
        write_json(suite_path / "suite_run.json", suite_run.to_dict())
    return submission


def _aggregate_trial_scores(
    values: list[float],
    passed: list[bool],
    method: str,
) -> float:
    """Apply the Suite-declared Trial aggregation method to one case capability."""
    if method == "mean":
        return float(mean(values))
    if method == "median":
        return float(median(values))
    if method == "worst":
        return float(min(values))
    if method == "pass_rate":
        return sum(1 for item in passed if item) / len(passed)
    raise ValueError(f"unsupported Trial aggregation method: {method}")


def _calculate_case_result(
    *,
    raw_case_result: dict[str, Any],
    trial: dict[str, Any],
    suite_directory: Path,
) -> dict[str, Any]:
    """Calculate Criterion weights and one Trial's task status."""
    evaluation = EvaluationSpec.from_dict(
        _read_json_object(suite_directory / trial["evaluation_spec"]["path"])
    )
    case_run = CaseRun.from_dict(
        _read_json_object(suite_directory / trial["case_run"]["path"])
    )
    raw_capabilities = {
        item["capability_id"]: item
        for item in raw_case_result["capability_results"]
    }
    capability_results: list[dict[str, Any]] = []
    any_hard_failure = False
    forced_case_failure = False
    collected_uncertainties: list[dict[str, Any]] = []
    for capability_rule in evaluation.capability_rules:
        capability_id = capability_rule["capability_id"]
        raw_capability = raw_capabilities[capability_id]
        raw_criteria = {
            item["criterion_id"]: item
            for item in raw_capability["criterion_results"]
        }
        raw_checks = {
            item["rule_id"]: item
            for item in raw_capability["hard_failure_checks"]
        }
        triggered_failures: list[dict[str, Any]] = []
        criterion_overrides: set[str] = set()
        capability_failed = False
        for failure_rule in capability_rule["hard_failure_rules"]:
            check = raw_checks[failure_rule["rule_id"]]
            if check["status"] == "triggered":
                any_hard_failure = True
                triggered = {
                    "rule_id": failure_rule["rule_id"],
                    "effect": failure_rule["effect"],
                    "reason": check["reason"],
                    "evidence_refs": check["evidence_refs"],
                }
                triggered_failures.append(triggered)
                if failure_rule["effect"] == "criterion_zero":
                    criterion_overrides.add(failure_rule["target_criterion_id"])
                elif failure_rule["effect"] == "capability_failed":
                    capability_failed = True
                elif failure_rule["effect"] == "case_failed":
                    forced_case_failure = True
            elif check["status"] == "uncertain":
                collected_uncertainties.append({
                    "type": "hard_failure_uncertain",
                    "case_id": trial["case_id"],
                    "trial_index": trial["trial_index"],
                    "capability_id": capability_id,
                    "rule_id": failure_rule["rule_id"],
                    "reason": check["reason"],
                })
        criterion_results: list[dict[str, Any]] = []
        capability_evaluable = True
        capability_score = 0.0
        for criterion_rule in capability_rule["criteria"]:
            raw_criterion = raw_criteria[criterion_rule["criterion_id"]]
            raw_score = raw_criterion["score"]
            if raw_criterion["status"] == "not_evaluable":
                capability_evaluable = False
                adjusted_score = None
                weighted_score = None
            else:
                adjusted_score = (
                    0.0
                    if criterion_rule["criterion_id"] in criterion_overrides
                    else float(raw_score)
                )
                weighted_score = adjusted_score * float(criterion_rule["weight"])
                capability_score += weighted_score
            criterion_results.append({
                "criterion_id": criterion_rule["criterion_id"],
                "status": raw_criterion["status"],
                "raw_score": raw_score,
                "score": adjusted_score,
                "weight": criterion_rule["weight"],
                "weighted_score": weighted_score,
                "reason": raw_criterion["reason"],
                "evidence_refs": raw_criterion["evidence_refs"],
                "confidence": raw_criterion["confidence"],
                "overridden_by_hard_failure": (
                    criterion_rule["criterion_id"] in criterion_overrides
                ),
            })
        final_score = round(capability_score, 10) if capability_evaluable else None
        passed = (
            None
            if final_score is None
            else final_score >= float(capability_rule["pass_threshold"])
            and not capability_failed
        )
        capability_results.append({
            "capability_id": capability_id,
            "score": final_score,
            "pass_threshold": capability_rule["pass_threshold"],
            "passed": passed,
            "criterion_results": criterion_results,
            "hard_failures": triggered_failures,
        })
        collected_uncertainties.extend(deepcopy(raw_capability["uncertainties"]))

    if case_run.execution["status"] == "infrastructure_failed" or any(
        result["score"] is None for result in capability_results
    ):
        task_status = "not_evaluable"
    else:
        required_passed = (
            all(
                not rule["required"]
                or next(
                    result["passed"]
                    for result in capability_results
                    if result["capability_id"] == rule["capability_id"]
                )
                for rule in evaluation.capability_rules
            )
            if evaluation.task_success_rule["required_capabilities_must_pass"]
            else True
        )
        execution_succeeded = case_run.execution["status"] == "completed"
        hard_failure_blocks = (
            forced_case_failure
            or evaluation.task_success_rule["hard_failure_causes_failure"]
            and any_hard_failure
        )
        task_status = (
            "success"
            if execution_succeeded and required_passed and not hard_failure_blocks
            else "failed"
        )
    return {
        "case_id": trial["case_id"],
        "trial_index": trial["trial_index"],
        "run_id": trial["run_id"],
        "task_status": task_status,
        "capability_results": capability_results,
        "uncertainties": collected_uncertainties,
    }


def _aggregate_capabilities(
    suite: SuiteSpec,
    case_results: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Aggregate Trial scores through cases and second-level capabilities."""
    results_by_case: dict[str, list[dict[str, Any]]] = {}
    for result in case_results:
        results_by_case.setdefault(result["case_id"], []).append(result)
    subcapability_scores: dict[str, dict[str, float | None]] = {}
    for case_entry in suite.cases:
        trials = sorted(
            results_by_case.get(case_entry["case_id"], []),
            key=lambda item: item["trial_index"],
        )
        for contribution in case_entry["capability_contributions"]:
            capability_id = contribution["capability_id"]
            scores: list[float] = []
            passed: list[bool] = []
            for trial in trials:
                result = next(
                    item
                    for item in trial["capability_results"]
                    if item["capability_id"] == capability_id
                )
                if result["score"] is not None:
                    scores.append(float(result["score"]))
                    passed.append(bool(result["passed"]))
            case_score = (
                _aggregate_trial_scores(
                    scores, passed, case_entry["trial_aggregation"]
                )
                if len(scores) == case_entry["expected_trials"]
                else None
            )
            subcapability_scores.setdefault(capability_id, {})[
                case_entry["case_id"]
            ] = case_score

    capability_results: list[dict[str, Any]] = []
    for capability in suite.capabilities:
        subcapability_results: list[dict[str, Any]] = []
        for subcapability in capability["subcapabilities"]:
            subcapability_id = subcapability["capability_id"]
            weighted_scores = []
            available_weight = 0.0
            total_weight = 0.0
            for case_entry in suite.cases:
                contribution = next(
                    (
                        item
                        for item in case_entry["capability_contributions"]
                        if item["capability_id"] == subcapability_id
                    ),
                    None,
                )
                if contribution is None:
                    continue
                weight = float(contribution["weight"])
                total_weight += weight
                case_score = subcapability_scores.get(subcapability_id, {}).get(
                    case_entry["case_id"]
                )
                if case_score is not None:
                    available_weight += weight
                    weighted_scores.append(float(case_score) * weight)
            coverage = available_weight / total_weight if total_weight else 0.0
            score = (
                sum(weighted_scores) / available_weight
                if available_weight > 0
                else None
            )
            subcapability_results.append({
                "capability_id": subcapability_id,
                "score": round(score, 10) if score is not None else None,
                "coverage": round(coverage, 10),
            })
        all_subcapabilities_available = all(
            item["score"] is not None for item in subcapability_results
        )
        capability_score = (
            sum(
                float(item["score"])
                * float(
                    next(
                        subcapability["weight"]
                        for subcapability in capability["subcapabilities"]
                        if subcapability["capability_id"] == item["capability_id"]
                    )
                )
                for item in subcapability_results
            )
            if all_subcapabilities_available
            else None
        )
        capability_coverage = sum(
            float(item["coverage"])
            * float(
                next(
                    subcapability["weight"]
                    for subcapability in capability["subcapabilities"]
                    if subcapability["capability_id"] == item["capability_id"]
                )
            )
            for item in subcapability_results
        )
        capability_results.append({
            "capability_id": capability["capability_id"],
            "name": capability["name"],
            "weight": capability["weight"],
            "score": (
                round(capability_score, 10)
                if capability_score is not None
                else None
            ),
            "coverage": round(capability_coverage, 10),
            "subcapabilities": subcapability_results,
        })
    return capability_results


def aggregate_suite_evaluation(
    suite_directory: str | Path,
    submission_path: str | Path | None = None,
) -> SuiteEvaluationResult:
    """Validate one submission and calculate the official deterministic result."""
    suite_path = Path(suite_directory).resolve()
    judge_path = Path(
        submission_path or suite_path / "evaluation" / "judge_submission.json"
    ).resolve()
    validate_judge_submission(suite_path, judge_path, persist=True)
    suite_run, suite, manifest, submission = _validate_submission_data(
        suite_path, judge_path
    )
    raw_results = {
        (item["case_id"], item["trial_index"], item["run_id"]): item
        for item in submission.case_results
    }
    case_results = [
        _calculate_case_result(
            raw_case_result=raw_results[
                (trial["case_id"], trial["trial_index"], trial["run_id"])
            ],
            trial=trial,
            suite_directory=suite_path,
        )
        for trial in manifest["trials"]
    ]
    capability_results = _aggregate_capabilities(suite, case_results)
    expected_trials = sum(entry["expected_trials"] for entry in suite.cases)
    evaluated_trials = sum(
        result["task_status"] != "not_evaluable" for result in case_results
    )
    not_evaluable_trials = len(case_results) - evaluated_trials
    complete_case_count = 0
    for case_entry in suite.cases:
        results = [
            result
            for result in case_results
            if result["case_id"] == case_entry["case_id"]
        ]
        if (
            len(results) == case_entry["expected_trials"]
            and all(result["task_status"] != "not_evaluable" for result in results)
        ):
            complete_case_count += 1
    case_coverage = complete_case_count / len(suite.cases)
    all_subcapabilities = [
        subcapability
        for capability in capability_results
        for subcapability in capability["subcapabilities"]
    ]
    capability_coverage = (
        sum(item["coverage"] for item in all_subcapabilities)
        / len(all_subcapabilities)
        if all_subcapabilities
        else 0.0
    )
    required_capabilities_complete = all(
        not suite_capability["required"]
        or next(
            result["score"] is not None
            for result in capability_results
            if result["capability_id"] == suite_capability["capability_id"]
        )
        for suite_capability in suite.capabilities
    )
    required_cases_complete = all(
        not case_entry["required"]
        or len(
            [
                result
                for result in case_results
                if result["case_id"] == case_entry["case_id"]
                and result["task_status"] != "not_evaluable"
            ]
        )
        == case_entry["expected_trials"]
        for case_entry in suite.cases
    )
    all_capabilities_available = all(
        result["score"] is not None for result in capability_results
    )
    evaluation_complete = (
        expected_trials == len(case_results)
        and case_coverage >= float(suite.coverage_policy["minimum_case_coverage"])
        and required_capabilities_complete
        and (
            not suite.coverage_policy["require_all_required_cases"]
            or required_cases_complete
        )
        and (
            not suite.coverage_policy["require_all_required_capabilities"]
            or required_capabilities_complete
        )
        and all_capabilities_available
    )
    overall_score = (
        sum(
            float(result["score"]) * float(result["weight"])
            for result in capability_results
        )
        if evaluation_complete
        else None
    )
    successful_tasks = sum(
        result["task_status"] == "success" for result in case_results
    )
    hard_failure_count = sum(
        len(capability["hard_failures"])
        for case_result in case_results
        for capability in case_result["capability_results"]
    )
    uncertainties = deepcopy(submission.global_uncertainties)
    for case_result in case_results:
        uncertainties.extend(deepcopy(case_result["uncertainties"]))
    relative_submission_path = judge_path.relative_to(suite_path).as_posix()
    result = SuiteEvaluationResult(
        suite_evaluation_id=f"seval_{uuid4().hex[:12]}",
        suite_run_id=suite_run.suite_run_id,
        suite_id=suite_run.suite_id,
        suite_version=suite_run.suite_version,
        status="completed" if evaluation_complete else "partial",
        subject={
            "agent_name": suite_run.subject["agent_name"],
            "agent_version": suite_run.subject["agent_version"],
            "models": deepcopy(suite_run.subject["models"]),
        },
        judge_submissions=[{
            "submission_id": submission.submission_id,
            "path": relative_submission_path,
            "hash": sha256_file(judge_path),
        }],
        coverage={
            "planned_cases": len(suite.cases),
            "evaluated_trials": evaluated_trials,
            "not_evaluable_trials": not_evaluable_trials,
            "case_coverage": round(case_coverage, 10),
            "capability_coverage": round(capability_coverage, 10),
        },
        case_results=case_results,
        capability_results=capability_results,
        overall_result={
            "score": round(overall_score, 10) if overall_score is not None else None,
            "score_100": (
                round(overall_score * 100, 6)
                if overall_score is not None
                else None
            ),
            "task_success_rate": (
                round(successful_tasks / evaluated_trials, 10)
                if evaluated_trials
                else 0.0
            ),
            "hard_failure_count": hard_failure_count,
            "evaluation_complete": evaluation_complete,
        },
        resource_usage=deepcopy(suite_run.resource_usage),
        uncertainties=uncertainties,
        validation_errors=[],
        evaluated_at=utc_now(),
    )
    result_path = write_json(
        suite_path / "evaluation" / "suite_evaluation.json",
        result.to_dict(),
    )
    suite_run.evaluation = {
        **suite_run.evaluation,
        "status": "evaluated",
        "judge_submission_paths": [relative_submission_path],
        "final_result_path": result_path.relative_to(suite_path).as_posix(),
    }
    write_json(suite_path / "suite_run.json", suite_run.to_dict())
    return result


def main() -> None:
    """Validate or aggregate a manually produced external JudgeSubmission."""
    parser = argparse.ArgumentParser(description="Validate and aggregate WPBench judging")
    parser.add_argument("suite_run_directory", type=Path)
    parser.add_argument("--submission", type=Path, default=None)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    if args.validate_only:
        submission = validate_judge_submission(
            args.suite_run_directory, args.submission
        )
        print(json.dumps({
            "status": "valid",
            "submission_id": submission.submission_id,
        }, ensure_ascii=False, indent=2))
        return
    result = aggregate_suite_evaluation(
        args.suite_run_directory, args.submission
    )
    print(json.dumps({
        "status": result.status,
        "suite_evaluation_id": result.suite_evaluation_id,
        "overall_result": result.overall_result,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
