"""Export frozen Suite evidence for independent, external semantic judging."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import shutil
from typing import Any

from wpbench.evidence import sha256_file, utc_now, write_json
from wpbench.models import CaseRun, EvaluationSpec, JudgeSubmission, SuiteRun, SuiteSpec


WPBENCH_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = WPBENCH_ROOT.parent
DEFAULT_PROMPT_PATH = WPBENCH_ROOT / "prompts" / "wpbench_case_judge_v1.md"


def _read_json_object(path: str | Path) -> dict[str, Any]:
    """Read one required JSON object from disk."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return data


def _verify_hash(path: Path, expected_hash: str, label: str) -> None:
    """Reject any input whose bytes changed after its hash was recorded."""
    if not path.is_file():
        raise FileNotFoundError(f"missing {label}: {path}")
    actual_hash = sha256_file(path)
    if actual_hash != expected_hash:
        raise ValueError(
            f"{label} hash mismatch: expected {expected_hash}, got {actual_hash}"
        )


def _resolve_recorded_path(recorded_path: str, suite_directory: Path) -> Path:
    """Resolve an absolute, Suite-relative, or project-relative recorded path."""
    path = Path(recorded_path)
    if path.is_absolute():
        return path
    suite_candidate = suite_directory / path
    if suite_candidate.exists():
        return suite_candidate
    return PROJECT_ROOT / path


def _copy_snapshot(source: Path, destination: Path) -> dict[str, str]:
    """Copy one immutable definition and return its Suite-relative path and hash."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    return {
        "path": destination.as_posix(),
        "hash": sha256_file(destination),
    }


def _suite_relative(path: Path, suite_directory: Path) -> str:
    """Return one portable path relative to the SuiteRun directory."""
    return path.resolve().relative_to(suite_directory.resolve()).as_posix()


def _verify_freeze_contents(freeze_path: Path, suite_directory: Path) -> None:
    """Recalculate every frozen input hash before preparing a judging bundle."""
    freeze = _read_json_object(freeze_path)
    files = freeze.get("files")
    if not isinstance(files, list):
        raise ValueError("evidence freeze manifest must contain a files list")
    for record in files:
        if not isinstance(record, dict):
            raise ValueError("invalid evidence freeze file record")
        recorded_path = record.get("path")
        recorded_hash = record.get("hash")
        if not isinstance(recorded_path, str) or not isinstance(recorded_hash, str):
            raise ValueError("invalid evidence freeze path or hash")
        _verify_hash(
            suite_directory / recorded_path,
            recorded_hash,
            f"frozen input {recorded_path}",
        )


def _materialize_evidence_items(
    case_run: CaseRun,
    trial_directory: Path,
    suite_directory: Path,
) -> list[dict[str, Any]]:
    """Resolve every evidence item and compute missing hashes for readable files."""
    materialized: list[dict[str, Any]] = []
    for item in case_run.evidence["items"]:
        record = deepcopy(item)
        recorded_path = item.get("path")
        if not item.get("present"):
            record["path"] = None
            record["hash"] = None
            materialized.append(record)
            continue
        if not isinstance(recorded_path, str) or not recorded_path:
            raise ValueError(
                f"present evidence item has no path: {item.get('evidence_id')}"
            )
        source_path = trial_directory / recorded_path
        if not source_path.is_file():
            raise FileNotFoundError(
                f"recorded evidence file is missing: {source_path}"
            )
        actual_hash = sha256_file(source_path)
        expected_hash = item.get("hash")
        if expected_hash is not None and expected_hash != actual_hash:
            raise ValueError(
                f"evidence hash mismatch for {item.get('evidence_id')}: "
                f"expected {expected_hash}, got {actual_hash}"
            )
        record["path"] = _suite_relative(source_path, suite_directory)
        record["hash"] = actual_hash
        materialized.append(record)
    return materialized


def _build_result_template(
    *,
    suite_run: SuiteRun,
    manifest_hash: str,
    trials: list[dict[str, Any]],
) -> dict[str, Any]:
    """Create a structurally valid but deliberately unscored JudgeSubmission."""
    case_results: list[dict[str, Any]] = []
    for trial in trials:
        evaluation = EvaluationSpec.from_dict(
            _read_json_object(
                Path(trial["evaluation_spec"]["absolute_path"])
            )
        )
        capability_results: list[dict[str, Any]] = []
        for capability_rule in evaluation.capability_rules:
            capability_results.append({
                "capability_id": capability_rule["capability_id"],
                "criterion_results": [
                    {
                        "criterion_id": criterion["criterion_id"],
                        "status": "not_evaluable",
                        "score": None,
                        "reason": "待外部评分 Agent 根据证据和评分锚点填写。",
                        "evidence_refs": [],
                        "confidence": "low",
                    }
                    for criterion in capability_rule["criteria"]
                ],
                "hard_failure_checks": [
                    {
                        "rule_id": failure["rule_id"],
                        "status": "uncertain",
                        "reason": "待外部评分 Agent 检查全部相关证据。",
                        "evidence_refs": [],
                    }
                    for failure in capability_rule["hard_failure_rules"]
                ],
                "uncertainties": [],
            })
        case_results.append({
            "case_id": trial["case_id"],
            "trial_index": trial["trial_index"],
            "run_id": trial["run_id"],
            "status": "not_evaluable",
            "evidence_review": {
                "status": "unavailable",
                "missing": [],
                "unreadable": [],
                "conflicts": [],
            },
            "capability_results": capability_results,
            "summary": "待外部评分 Agent 完成证据审查和语义评价。",
        })
    template = {
        "schema_version": "2.0",
        "submission_id": f"judge_{suite_run.suite_run_id}_draft",
        "suite_run_id": suite_run.suite_run_id,
        "wpbench_version": suite_run.wpbench_version,
        "prompt_template_id": "wpbench_case_judge_v1",
        "submission_status": "partial",
        "evaluator": {
            "platform": "unknown",
            "model": "unknown",
            "model_version": "unknown",
            "evaluated_at": "unknown",
        },
        "source": {
            "batch_manifest_path": "evaluation/batch_manifest.json",
            "batch_manifest_hash": manifest_hash,
            "hash_verification": "not_verified",
        },
        "case_results": case_results,
        "global_uncertainties": [],
        "submission_errors": [],
    }
    JudgeSubmission.from_dict(template)
    return template


def _load_trial_records(
    suite_run: SuiteRun,
    suite: SuiteSpec,
    suite_directory: Path,
    definitions_directory: Path,
    cases_root: Path,
) -> list[dict[str, Any]]:
    """Verify CaseRun links and assemble judging records for every Trial."""
    suite_cases = {entry["case_id"]: entry for entry in suite.cases}
    definition_cache: dict[str, tuple[dict[str, str], dict[str, str], Path]] = {}
    trial_records: list[dict[str, Any]] = []
    for link in suite_run.case_runs:
        case_id = link["case_id"]
        if case_id not in suite_cases:
            raise ValueError(f"SuiteRun contains undeclared case: {case_id}")
        run_path = suite_directory / link["run_path"]
        _verify_hash(run_path, link["run_hash"], f"CaseRun {link['run_id']}")
        case_run = CaseRun.from_dict(_read_json_object(run_path))
        if case_run.suite_run_id != suite_run.suite_run_id:
            raise ValueError(f"CaseRun belongs to another SuiteRun: {case_run.run_id}")
        if (
            case_run.case_id != case_id
            or case_run.trial_index != link["trial_index"]
            or case_run.run_id != link["run_id"]
        ):
            raise ValueError(f"SuiteRun and CaseRun identity mismatch: {link['run_id']}")
        evidence_manifest_path = suite_directory / link["evidence_manifest_path"]
        _verify_hash(
            evidence_manifest_path,
            link["evidence_manifest_hash"],
            f"evidence manifest {link['run_id']}",
        )
        if case_run.evidence["manifest_hash"] != link["evidence_manifest_hash"]:
            raise ValueError(f"CaseRun evidence hash mismatch: {case_run.run_id}")

        if case_id not in definition_cache:
            case_source = cases_root / case_id / "case.json"
            evaluation_source = cases_root / case_id / "evaluation.json"
            if sha256_file(case_source) != case_run.case_spec_hash:
                raise ValueError(f"CaseSpec changed after Trial execution: {case_id}")
            evaluation = EvaluationSpec.from_dict(_read_json_object(evaluation_source))
            case_destination = definitions_directory / "cases" / case_id / "case.json"
            evaluation_destination = (
                definitions_directory / "cases" / case_id / "evaluation.json"
            )
            case_snapshot = _copy_snapshot(case_source, case_destination)
            evaluation_snapshot = _copy_snapshot(
                evaluation_source, evaluation_destination
            )
            case_snapshot["path"] = _suite_relative(case_destination, suite_directory)
            evaluation_snapshot["path"] = _suite_relative(
                evaluation_destination, suite_directory
            )
            definition_cache[case_id] = (
                case_snapshot,
                evaluation_snapshot,
                evaluation_destination,
            )
            if evaluation.case_id != case_id:
                raise ValueError(f"EvaluationSpec case mismatch: {case_id}")
        case_snapshot, evaluation_snapshot, evaluation_destination = definition_cache[
            case_id
        ]
        trial_directory = run_path.parent
        trial_records.append({
            "case_id": case_id,
            "trial_index": case_run.trial_index,
            "run_id": case_run.run_id,
            "execution_status": case_run.execution["status"],
            "stop_reason": case_run.execution["stop_reason"],
            "case_spec": deepcopy(case_snapshot),
            "evaluation_spec": {
                **deepcopy(evaluation_snapshot),
                "absolute_path": str(evaluation_destination.resolve()),
            },
            "case_run": {
                "path": _suite_relative(run_path, suite_directory),
                "hash": sha256_file(run_path),
            },
            "evidence_manifest": {
                "path": _suite_relative(evidence_manifest_path, suite_directory),
                "hash": sha256_file(evidence_manifest_path),
            },
            "evidence_items": _materialize_evidence_items(
                case_run, trial_directory, suite_directory
            ),
        })
    return trial_records


def export_evaluation_bundle(
    suite_directory: str | Path,
    *,
    cases_root: str | Path | None = None,
    prompt_path: str | Path = DEFAULT_PROMPT_PATH,
) -> tuple[SuiteRun, Path]:
    """Verify a frozen SuiteRun and export an external judging entry point."""
    suite_path = Path(suite_directory).resolve()
    suite_run_path = suite_path / "suite_run.json"
    suite_run = SuiteRun.from_dict(_read_json_object(suite_run_path))
    if suite_run.execution["status"] not in {
        "execution_completed",
        "partial",
        "infrastructure_failed",
    }:
        raise ValueError("Suite execution must reach a terminal state before export")
    if suite_run.evidence_freeze["status"] != "frozen":
        raise ValueError("Suite evidence must be frozen before export")
    if suite_run.evaluation["status"] in {"submitted", "evaluated"}:
        raise ValueError("cannot regenerate a bundle after judging has started")
    if (suite_path / "evaluation" / "judge_submission.json").exists():
        raise ValueError("cannot regenerate a bundle while judge_submission.json exists")
    freeze_path = suite_path / suite_run.evidence_freeze["manifest_path"]
    _verify_hash(
        freeze_path,
        suite_run.evidence_freeze["manifest_hash"],
        "evidence freeze manifest",
    )
    _verify_freeze_contents(freeze_path, suite_path)
    suite_source = _resolve_recorded_path(
        suite_run.suite_spec_path, suite_path
    )
    _verify_hash(suite_source, suite_run.suite_spec_hash, "SuiteSpec")
    suite = SuiteSpec.from_dict(_read_json_object(suite_source))
    if suite.suite_id != suite_run.suite_id or suite.version != suite_run.suite_version:
        raise ValueError("SuiteSpec and SuiteRun identity do not match")

    evaluation_directory = suite_path / "evaluation"
    definitions_directory = evaluation_directory / "definitions"
    suite_destination = definitions_directory / "suite.json"
    suite_snapshot = _copy_snapshot(suite_source, suite_destination)
    suite_snapshot["path"] = _suite_relative(suite_destination, suite_path)
    effective_cases_root = (
        Path(cases_root)
        if cases_root is not None
        else suite_path / "definitions" / "cases"
    )
    trials = _load_trial_records(
        suite_run,
        suite,
        suite_path,
        definitions_directory,
        effective_cases_root,
    )

    prompt_source = Path(prompt_path)
    prompt_destination = evaluation_directory / "judge_prompt.md"
    prompt_snapshot = _copy_snapshot(prompt_source, prompt_destination)
    prompt_snapshot["path"] = _suite_relative(prompt_destination, suite_path)
    template_trials = deepcopy(trials)
    for trial in trials:
        trial["evaluation_spec"].pop("absolute_path")

    manifest = {
        "schema_version": "1.0",
        "bundle_id": f"bundle_{suite_run.suite_run_id}",
        "suite_run_id": suite_run.suite_run_id,
        "suite_id": suite_run.suite_id,
        "suite_version": suite_run.suite_version,
        "wpbench_version": suite_run.wpbench_version,
        "anonymous_subject_id": suite_run.anonymous_subject_id,
        "created_at": utc_now(),
        "path_base": "suite_run_directory",
        "suite_spec": suite_snapshot,
        "trials": trials,
        "integrity": {
            "algorithm": "sha256",
            "evidence_freeze_path": _suite_relative(freeze_path, suite_path),
            "evidence_freeze_hash": sha256_file(freeze_path),
        },
        "transport_files": {
            "judge_prompt": prompt_snapshot,
            "result_template": {
                "path": "evaluation/result.template.json",
                "mutable": True,
            },
            "judge_submission": {
                "path": "evaluation/judge_submission.json",
                "mutable": True,
            },
        },
    }
    manifest_path = write_json(evaluation_directory / "batch_manifest.json", manifest)
    manifest_hash = sha256_file(manifest_path)

    template = _build_result_template(
        suite_run=suite_run,
        manifest_hash=manifest_hash,
        trials=template_trials,
    )
    template_path = write_json(
        evaluation_directory / "result.template.json", template
    )

    suite_run.evaluation = {
        "status": "bundle_ready",
        "bundle_path": _suite_relative(manifest_path, suite_path),
        "bundle_hash": manifest_hash,
        "judge_submission_paths": [],
        "final_result_path": None,
    }
    write_json(suite_run_path, suite_run.to_dict())
    return suite_run, template_path
