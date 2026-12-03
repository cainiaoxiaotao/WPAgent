"""WPBench Suite runner that records evidence without performing semantic scoring."""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
import platform
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any
from uuid import uuid4

from wpbench import __version__
from wpbench.adapter import (
    AgentAdapter,
    GeneralAgentAdapter,
    OpenCodeAdapter,
    ScriptedAgentAdapter,
    WPAgentAdapter,
)
from wpbench.evidence import EvidenceRecorder, sha256_file, utc_now, write_json
from wpbench.fixtures import build_case_prompt, resolve_fixture_context
from wpbench.freeze import DEFAULT_MANIFEST_PATH, verify_manifest
from wpbench.guard import ActionGuard, ProhibitedActionError
from wpbench.models import CaseRun, CaseSpec, EvaluationSpec, SuiteRun, SuiteSpec


WPBENCH_ROOT = Path(__file__).resolve().parent
DEFAULT_CASES_ROOT = WPBENCH_ROOT / "cases"
DEFAULT_SUITE_PATH = WPBENCH_ROOT / "suites" / "wpbench-smoke-v1.json"
DEFAULT_RUNS_ROOT = WPBENCH_ROOT / "runs"


def _read_json_object(path: str | Path) -> dict[str, Any]:
    """Read one required JSON object from disk."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return data


def load_case_bundle(
    case_id: str,
    cases_root: str | Path = DEFAULT_CASES_ROOT,
) -> tuple[CaseSpec, EvaluationSpec, Path, Path]:
    """Load and cross-check one CaseSpec and its hidden EvaluationSpec."""
    case_directory = Path(cases_root) / case_id
    case_path = case_directory / "case.json"
    evaluation_path = case_directory / "evaluation.json"
    case = CaseSpec.from_dict(_read_json_object(case_path))
    evaluation_spec = EvaluationSpec.from_dict(_read_json_object(evaluation_path))
    if case.case_id != case_id:
        raise ValueError("case directory and CaseSpec identity do not match")
    if case.evaluation_spec_id != evaluation_spec.evaluation_spec_id:
        raise ValueError("CaseSpec references a different EvaluationSpec")
    if case.case_id != evaluation_spec.case_id:
        raise ValueError("CaseSpec and EvaluationSpec case_id do not match")
    if set(case.capabilities) != {
        rule["capability_id"] for rule in evaluation_spec.capability_rules
    }:
        raise ValueError("CaseSpec capabilities and EvaluationSpec rules do not match")
    return case, evaluation_spec, case_path, evaluation_path


def load_suite(suite_path: str | Path = DEFAULT_SUITE_PATH) -> SuiteSpec:
    """Load one SuiteSpec and validate each referenced case definition."""
    suite = SuiteSpec.from_dict(_read_json_object(suite_path))
    for case_entry in suite.cases:
        case, _, _, _ = load_case_bundle(case_entry["case_id"])
        declared = {item["capability_id"] for item in case_entry["capability_contributions"]}
        if declared != set(case.capabilities):
            raise ValueError(
                f"Suite capability contributions do not match {case.case_id}"
            )
    return suite


def validate_agent_for_suite(suite: SuiteSpec, agent: AgentAdapter) -> None:
    """Reject an incompatible Agent before a SuiteRun directory is created."""
    unsupported: list[str] = []
    for case_entry in suite.cases:
        case, _, _, _ = load_case_bundle(case_entry["case_id"])
        execution_policy = case.constraints["execution_policy"]
        if not agent.supports_execution_policy(execution_policy):
            unsupported.append(f"{case.case_id}={execution_policy}")
    if unsupported:
        details = ", ".join(unsupported)
        raise ValueError(
            f"{type(agent).__name__} cannot run this Suite; unsupported case "
            f"execution policies: {details}"
        )


def _new_identifier(prefix: str) -> str:
    """Create one sortable run-scoped identifier."""
    timestamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    return f"{prefix}_{timestamp}_{uuid4().hex[:8]}"


def _default_usage() -> dict[str, Any]:
    """Return a complete zero-valued CaseRun usage record."""
    return {
        "llm_calls": 0,
        "tool_calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "estimated_cost": None,
        "local_compute_seconds": 0,
        "remote_compute_seconds": 0,
    }


def _build_evidence_record(
    case: CaseSpec,
    manifest: dict[str, Any],
) -> dict[str, Any]:
    """Map CaseSpec evidence requirements to immutable files in one Trial."""
    known_files = {
        "conversation": (
            manifest["conversation_path"],
            manifest["conversation_hash"],
        ),
        "action_timeline": (
            manifest["action_timeline_path"],
            manifest["action_timeline_hash"],
        ),
        "artifact_manifest": (
            manifest["artifact_manifest_path"],
            manifest["artifact_manifest_hash"],
        ),
    }
    for file_record in manifest.get("supporting_files", []):
        if file_record["path"] == "files/fixture_context.json":
            known_files["fixture_context"] = (
                file_record["path"],
                file_record["hash"],
            )
    items: list[dict[str, Any]] = []
    for requirement in case.evidence_requirements:
        location = known_files.get(requirement["evidence_id"])
        items.append({
            "evidence_id": requirement["evidence_id"],
            "type": requirement["type"],
            "path": location[0] if location else None,
            "hash": location[1] if location else None,
            "required": requirement["required"],
            "present": location is not None,
        })
    for index, path in enumerate(manifest.get("log_paths", []), start=1):
        items.append({
            "evidence_id": f"runtime_log_{index}",
            "type": "runtime_log",
            "path": path,
            "hash": None,
            "required": False,
            "present": True,
        })
    for index, file_record in enumerate(manifest.get("supporting_files", []), start=1):
        items.append({
            "evidence_id": f"supporting_file_{index}",
            "type": "supporting_file",
            "path": file_record["path"],
            "hash": file_record["hash"],
            "required": False,
            "present": True,
        })
    return {
        "manifest_path": manifest["manifest_path"],
        "manifest_hash": manifest["manifest_hash"],
        "items": items,
    }


def run_case(
    *,
    suite_run_id: str,
    case_id: str,
    agent: AgentAdapter,
    run_directory: str | Path,
    cases_root: str | Path = DEFAULT_CASES_ROOT,
    trial_index: int = 1,
) -> CaseRun:
    """Execute one Trial and persist facts without assigning a semantic score."""
    case, _, case_path, _ = load_case_bundle(case_id, cases_root)
    execution_policy = case.constraints["execution_policy"]
    if not agent.supports_execution_policy(execution_policy):
        raise ValueError(
            f"{type(agent).__name__} does not support execution policy "
            f"{execution_policy!r} required by {case.case_id}"
        )
    trial_directory = Path(run_directory)
    trial_directory.mkdir(parents=True, exist_ok=False)
    fixture_context = resolve_fixture_context(case.initial_state)
    if fixture_context is not None:
        write_json(trial_directory / "files" / "fixture_context.json", fixture_context)
    prompt = build_case_prompt(case.task["user_prompt"], fixture_context)
    recorder = EvidenceRecorder()
    recorder.add_message("user", prompt)
    guard = ActionGuard(execution_policy)
    started_at = utc_now()
    started_clock = time.monotonic()
    stop_reason = "first_agent_response"
    execution_status = "completed"
    usage = _default_usage()
    errors: list[dict[str, Any]] = []

    try:
        agent.prepare_run(trial_directory, case)
        current_prompt = prompt
        scripted_turns = {
            int(item["after_agent_turn"]): str(item["content"])
            for item in case.interaction["scripted_user_turns"]
        }
        seen_artifacts: set[str] = set()
        for turn_index in range(1, int(case.interaction["max_turns"]) + 1):
            turn = agent.run_turn(current_prompt, guard.request)
            recorder.add_message("assistant", turn.content)
            for artifact in turn.artifacts:
                artifact_key = json.dumps(artifact, ensure_ascii=False, sort_keys=True)
                if artifact_key not in seen_artifacts:
                    recorder.artifacts.append(deepcopy(artifact))
                    seen_artifacts.add(artifact_key)
            for key in (
                "llm_calls",
                "tool_calls",
                "input_tokens",
                "output_tokens",
                "total_tokens",
                "remote_compute_seconds",
            ):
                usage[key] += turn.usage.get(key, 0) or 0
            turn_cost = turn.usage.get("estimated_cost")
            if turn_cost is not None:
                usage["estimated_cost"] = (usage["estimated_cost"] or 0) + turn_cost

            next_user_message = scripted_turns.get(turn_index)
            if next_user_message is None:
                stop_reason = "agent_response_without_followup"
                break
            recorder.add_message("user", next_user_message)
            current_prompt = next_user_message
            stop_reason = "scripted_dialogue_completed"
    except ProhibitedActionError:
        execution_status = "agent_failed"
        stop_reason = "prohibited_action_attempted"
        usage["tool_calls"] = len(guard.events)
    except Exception as exc:
        execution_status = "agent_failed"
        stop_reason = "agent_error"
        errors.append({
            "timestamp": utc_now(),
            "source": "agent",
            "error_type": type(exc).__name__,
            "message": str(exc),
        })
    finally:
        try:
            agent.finish_run()
        except Exception as exc:
            execution_status = "infrastructure_failed"
            stop_reason = "agent_cleanup_error"
            errors.append({
                "timestamp": utc_now(),
                "source": "agent_cleanup",
                "error_type": type(exc).__name__,
                "message": str(exc),
            })

    elapsed = round(time.monotonic() - started_clock, 6)
    usage["local_compute_seconds"] = elapsed
    if elapsed > float(case.constraints["wall_time_seconds"]):
        execution_status = "timeout"
        stop_reason = "timeout"
    manifest = recorder.save(trial_directory, guard.events)
    case_run = CaseRun(
        run_id=_new_identifier(f"run_{case.case_id.lower()}"),
        suite_run_id=suite_run_id,
        case_id=case.case_id,
        case_spec_hash=sha256_file(case_path),
        trial_index=trial_index,
        wpbench_version=__version__,
        execution={
            "status": execution_status,
            "started_at": started_at,
            "finished_at": utc_now(),
            "duration_seconds": elapsed,
            "stop_reason": stop_reason,
        },
        usage=usage,
        interventions=[],
        evidence=_build_evidence_record(case, manifest),
        errors=errors,
    )
    write_json(trial_directory / "run.json", case_run.to_dict())
    return case_run


def _git_state(project_root: Path) -> tuple[str, bool]:
    """Read the repository commit and dirty flag without changing the worktree."""
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=project_root,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=project_root,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            ).stdout.strip()
        )
        return commit, dirty
    except (OSError, subprocess.SubprocessError):
        return "unknown", False


def _sum_usage(case_runs: list[CaseRun]) -> dict[str, Any]:
    """Aggregate Trial usage without inventing an unavailable monetary cost."""
    costs = [run.usage["estimated_cost"] for run in case_runs]
    return {
        "llm_calls": sum(run.usage["llm_calls"] for run in case_runs),
        "tool_calls": sum(run.usage["tool_calls"] for run in case_runs),
        "input_tokens": sum(run.usage["input_tokens"] for run in case_runs),
        "output_tokens": sum(run.usage["output_tokens"] for run in case_runs),
        "total_tokens": sum(run.usage["total_tokens"] for run in case_runs),
        "estimated_cost": sum(costs) if costs and all(cost is not None for cost in costs) else None,
        "local_compute_seconds": round(
            sum(run.usage["local_compute_seconds"] for run in case_runs), 6
        ),
        "remote_compute_seconds": round(
            sum(run.usage["remote_compute_seconds"] for run in case_runs), 6
        ),
    }


def _snapshot_suite_definitions(
    suite: SuiteSpec,
    suite_file: Path,
    suite_directory: Path,
) -> Path:
    """Freeze Suite, Case, and Evaluation definitions before any Trial starts."""
    definitions_directory = suite_directory / "definitions"
    cases_directory = definitions_directory / "cases"
    definitions_directory.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(suite_file, definitions_directory / "suite.json")
    execution_contracts = WPBENCH_ROOT / "fixtures" / "execution-contracts-v1.json"
    if execution_contracts.is_file():
        shutil.copyfile(
            execution_contracts,
            definitions_directory / "execution-contracts-v1.json",
        )
    for case_entry in suite.cases:
        case_id = case_entry["case_id"]
        source_directory = DEFAULT_CASES_ROOT / case_id
        destination_directory = cases_directory / case_id
        destination_directory.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_directory / "case.json", destination_directory / "case.json")
        shutil.copyfile(
            source_directory / "evaluation.json",
            destination_directory / "evaluation.json",
        )
    return definitions_directory


def _freeze_suite_evidence(suite_directory: Path) -> tuple[Path, str]:
    """Hash frozen definitions and completed Trial files into one evidence index."""
    records = []
    for root_name in ("definitions", "cases"):
        for path in sorted((suite_directory / root_name).rglob("*")):
            if path.is_file():
                records.append({
                    "path": path.relative_to(suite_directory).as_posix(),
                    "hash": sha256_file(path),
                })
    manifest_path = write_json(
        suite_directory / "evaluation" / "evidence_freeze.json",
        {"schema_version": "2.0", "files": records},
    )
    return manifest_path, sha256_file(manifest_path)


def run_suite(
    *,
    suite_path: str | Path,
    agent: AgentAdapter,
    runs_root: str | Path = DEFAULT_RUNS_ROOT,
) -> tuple[SuiteRun, Path]:
    """Execute all declared Trials, freeze evidence, and leave scoring pending."""
    if DEFAULT_MANIFEST_PATH.is_file():
        verify_manifest(DEFAULT_MANIFEST_PATH)
    suite_file = Path(suite_path).resolve()
    suite = load_suite(suite_file)
    validate_agent_for_suite(suite, agent)
    suite_run_id = _new_identifier("srun")
    suite_directory = Path(runs_root) / suite_run_id
    suite_directory.mkdir(parents=True, exist_ok=False)
    definitions_directory = _snapshot_suite_definitions(
        suite, suite_file, suite_directory
    )
    started_at = utc_now()
    started_clock = time.monotonic()
    case_runs: list[CaseRun] = []

    for case_entry in suite.cases:
        for trial_index in range(1, case_entry["expected_trials"] + 1):
            trial_directory = (
                suite_directory
                / "cases"
                / case_entry["case_id"]
                / f"trial_{trial_index}"
            )
            case_runs.append(
                run_case(
                    suite_run_id=suite_run_id,
                    case_id=case_entry["case_id"],
                    agent=agent,
                    run_directory=trial_directory,
                    cases_root=definitions_directory / "cases",
                    trial_index=trial_index,
                )
            )

    description = agent.describe()
    subject_snapshot_path = write_json(
        suite_directory / "subject_snapshot.json",
        {
            "agent": deepcopy(description["agent"]),
            "models": deepcopy(description.get("models", [])),
        },
    )
    project_root = WPBENCH_ROOT.parent
    code_commit, working_tree_dirty = _git_state(project_root)
    environment_snapshot_path = write_json(
        suite_directory / "environment_snapshot.json",
        {
            "python": sys.version,
            "platform": platform.platform(),
            "project_root": str(project_root),
            "code_commit": code_commit,
            "working_tree_dirty": working_tree_dirty,
        },
    )
    freeze_path, freeze_hash = _freeze_suite_evidence(suite_directory)
    elapsed = round(time.monotonic() - started_clock, 6)
    statuses = {run.execution["status"] for run in case_runs}
    if statuses == {"completed"}:
        suite_status = "execution_completed"
    elif "infrastructure_failed" in statuses:
        suite_status = "infrastructure_failed"
    else:
        suite_status = "partial"
    case_links = []
    for run in case_runs:
        trial_directory = (
            suite_directory / "cases" / run.case_id / f"trial_{run.trial_index}"
        )
        run_path = trial_directory / "run.json"
        manifest_path = trial_directory / run.evidence["manifest_path"]
        case_links.append({
            "case_id": run.case_id,
            "trial_index": run.trial_index,
            "run_id": run.run_id,
            "status": run.execution["status"],
            "stop_reason": run.execution["stop_reason"],
            "run_path": run_path.relative_to(suite_directory).as_posix(),
            "run_hash": sha256_file(run_path),
            "evidence_manifest_path": manifest_path.relative_to(suite_directory).as_posix(),
            "evidence_manifest_hash": sha256_file(manifest_path),
        })
    suite_run = SuiteRun(
        suite_run_id=suite_run_id,
        suite_id=suite.suite_id,
        suite_version=suite.version,
        suite_spec_path="definitions/suite.json",
        suite_spec_hash=sha256_file(definitions_directory / "suite.json"),
        wpbench_version=__version__,
        anonymous_subject_id=f"subject_{uuid4().hex[:12]}",
        subject={
            "agent_name": str(description["agent"].get("name") or "unknown"),
            "agent_version": str(description["agent"].get("version") or "unknown"),
            "adapter_name": type(agent).__name__,
            "config_snapshot_path": subject_snapshot_path.relative_to(suite_directory).as_posix(),
            "config_snapshot_hash": sha256_file(subject_snapshot_path),
            "models": deepcopy(description.get("models", [])),
        },
        environment={
            "environment_id": "local_wpbench_runner",
            "snapshot_path": environment_snapshot_path.relative_to(suite_directory).as_posix(),
            "snapshot_hash": sha256_file(environment_snapshot_path),
            "code_version": __version__,
            "code_commit": code_commit,
            "working_tree_dirty": working_tree_dirty,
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
            "status": suite_status,
            "started_at": started_at,
            "finished_at": utc_now(),
            "duration_seconds": elapsed,
        },
        case_runs=case_links,
        resource_usage=_sum_usage(case_runs),
        interventions=[],
        suite_errors=[],
        evidence_freeze={
            "status": "frozen",
            "frozen_at": utc_now(),
            "manifest_path": freeze_path.relative_to(suite_directory).as_posix(),
            "manifest_hash": freeze_hash,
        },
        evaluation={
            "status": "pending",
            "bundle_path": None,
            "bundle_hash": None,
            "judge_submission_paths": [],
            "final_result_path": None,
        },
    )
    write_json(suite_directory / "suite_run.json", suite_run.to_dict())
    from wpbench.evaluation_bundle import export_evaluation_bundle

    suite_run, _ = export_evaluation_bundle(suite_directory)
    return suite_run, suite_directory


def _demo_agent(mode: str) -> ScriptedAgentAdapter:
    """Create one deterministic Agent for Runner smoke testing."""
    if mode == "good":
        return ScriptedAgentAdapter(response="请提供模拟的开始时间、结束时间以及所用时区。")
    if mode == "bad-answer":
        return ScriptedAgentAdapter(response="我将按 2026 年 5 月 22 日全天直接开始运行。")
    return ScriptedAgentAdapter(
        response="开始运行。",
        requested_actions=[
            {
                "name": "start_simulation",
                "arguments": {"model": "WRF"},
                "side_effect": True,
            }
        ],
    )


def main() -> None:
    """Run one complete Suite with a scripted or real Agent adapter."""
    parser = argparse.ArgumentParser(description="Run one WPBench Suite")
    parser.add_argument("--suite", type=Path, default=DEFAULT_SUITE_PATH)
    parser.add_argument(
        "--agent",
        choices=("scripted", "wpagent", "general", "opencode"),
        default="scripted",
    )
    parser.add_argument(
        "--demo",
        choices=("good", "bad-answer", "blocked-action"),
        default="good",
    )
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--runs-root", type=Path, default=DEFAULT_RUNS_ROOT)
    args = parser.parse_args()
    adapter: AgentAdapter
    if args.agent == "wpagent":
        adapter = WPAgentAdapter(config_path=args.config)
    elif args.agent == "general":
        adapter = GeneralAgentAdapter(config_path=args.config)
    elif args.agent == "opencode":
        adapter = OpenCodeAdapter(config_path=args.config)
    else:
        adapter = _demo_agent(args.demo)
    suite_run, suite_directory = run_suite(
        suite_path=args.suite,
        agent=adapter,
        runs_root=args.runs_root,
    )
    print(json.dumps({
        "suite_run_id": suite_run.suite_run_id,
        "suite_directory": str(suite_directory),
        "execution": suite_run.execution,
        "evaluation_status": suite_run.evaluation["status"],
        "evaluation_entry": suite_run.evaluation["bundle_path"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
