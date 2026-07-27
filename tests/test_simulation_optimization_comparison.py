"""Model-agnostic simulation optimization contract and evidence tests."""

from __future__ import annotations

import importlib.util
import hashlib
import json
import shutil
from pathlib import Path
from types import ModuleType


_ROOT = Path(__file__).parents[1]
_SCRIPTS = _ROOT / "skills" / "simulation-optimization" / "scripts"


def _load_module(name: str) -> ModuleType:
    """Load one Skill script as an isolated test module."""
    path = _SCRIPTS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_path(name: str, path: Path) -> ModuleType:
    """Load a script copied into a SimulationCase-like work directory."""
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_VALIDATOR = _load_module("validate_contract")
_COMPARISON = _load_module("candidate_comparison")
_BUNDLE = _load_module("validate_optimization_bundle")


def _contract(
    *,
    effect_mode: str = "absolute",
    effect_value: float = 0.2,
    evidence_role: str = "model_internal",
    requires_independent: bool = False,
    evaluation_purpose: str | None = None,
) -> dict:
    """Return a generic frozen contract with no model-specific assumptions."""
    references = []
    if evidence_role != "model_internal":
        references.append(
            {
                "id": "reference-1",
                "role": evidence_role,
                "artifact_id": "artifact-reference-1",
                "variables": ["signal"],
                "metadata": {"unit": "unit-x"},
            }
        )
    return {
        "schema_version": "1.0",
        "contract_id": "contract-generic-1",
        "simulation_case_id": "simulation-case-new",
        "target_model": "MODEL-X",
        "research_goal": "Evaluate a generic simulated signal.",
        "evaluation_purpose": (
            evaluation_purpose
            or (
                "predictive_skill"
                if evidence_role in {"independent", "held_out"}
                else "sensitivity_analysis"
            )
        ),
        "status": "frozen",
        "comparison": {
            "time_key": "time",
            "alignment": "exact",
            "exclude_initial": True,
            "minimum_common_times": 2,
        },
        "objectives": [
            {
                "id": "objective-signal",
                "metric_path": "metrics.signal",
                "direction": "maximize",
                "aggregation": "mean",
                "evidence_role": evidence_role,
                "unit": "unit-x",
                "scientific_rationale": (
                    "The signal directly measures the declared response."
                ),
                "success_interpretation": (
                    "The result supports only the declared evidence scope."
                ),
                "minimum_effect": {
                    "mode": effect_mode,
                    "value": effect_value,
                },
            }
        ],
        "hard_constraints": [
            {
                "id": "outputs-complete",
                "check_path": "checks.outputs_complete",
                "required_value": True,
                "on_failure": "invalid_experiment",
            }
        ],
        "protected_metrics": [
            {
                "id": "protected-state",
                "metric_path": "metrics.protected",
                "aggregation": "mean",
                "unit": "unit-y",
                "mode": "max_absolute_change",
                "threshold": 0.5,
            }
        ],
        "reference_datasets": references,
        "acceptance_requires_independent_evidence": requires_independent,
        "stop_conditions": ["Objective improves and protection passes."],
    }


def _message(message_id: str, content: str) -> dict:
    """Return one persisted user message."""
    return {
        "message_id": message_id,
        "role": "user",
        "content": content,
    }


def _confirmation(
    message_id: str,
    content: str,
    *,
    scope: str,
    action: str,
) -> dict:
    """Return a confirmation bound to exact persisted message content."""
    return {
        "status": "confirmed",
        "scope": scope,
        "action": action,
        "message_id": message_id,
        "message_content": content,
        "message_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
    }


def _document_paths(*, candidate: bool) -> dict[str, str]:
    """Return canonical bundle filenames."""
    paths = {
        "evaluation_contract": "evaluation_contract.json",
        "hypothesis_cards": "hypothesis_cards.json",
        "optimization_decision": "optimization_decision.json",
    }
    if candidate:
        paths.update(
            {
                "experiment_plan": "experiment_plan.json",
                "optimization_evidence": "optimization_evidence.json",
                "baseline_metrics": "metric_package_baseline.json",
                "candidate_metrics": "metric_package_candidate.json",
            }
        )
    return paths


def _write_documents(
    base_dir: Path,
    decision: dict,
    values: dict[str, dict],
) -> None:
    """Write the exact UTF-8 documents consumed by the bundle gate."""
    for name, value in values.items():
        path = base_dir / decision["document_paths"][name]
        _BUNDLE.write_json(path, value)


def _package(run_id: str, values: list[float]) -> dict:
    """Return one generic metric package with normalized UTC times."""
    times = [
        "2030-01-01T00:00:00Z",
        "2030-01-01T01:00:00Z",
        "2030-01-01T02:00:00Z",
    ]
    return {
        "schema_version": "1.0",
        "simulation_case_id": "simulation-case-new",
        "run_id": run_id,
        "config_version_id": f"config-{run_id}",
        "model": "MODEL-X",
        "source_artifact_ids": [f"artifact-{run_id}"],
        "generator": {
            "type": "tool",
            "name": "generic_metric_extractor",
        },
        "checks": {"outputs_complete": True},
        "records": [
            {
                "time": time,
                "metrics": {
                    "signal": value,
                    "protected": 100.0 + index * 0.1,
                },
            }
            for index, (time, value) in enumerate(zip(times, values))
        ],
        "metric_units": {
            "metrics.signal": "unit-x",
            "metrics.protected": "unit-y",
        },
        "provenance": [],
    }


def test_generic_contract_and_full_period_comparison():
    """The framework must work for arbitrary models and new case IDs."""
    contract = _contract()
    baseline = _package("run-baseline", [10.0, 10.0, 10.0])
    candidate = _package("run-candidate", [10.0, 10.5, 10.5])

    assert _VALIDATOR.validate_contract(contract)["valid"]
    evidence = _COMPARISON.compare(contract, baseline, candidate)

    assert evidence["evidence_status"] == "supported"
    assert evidence["evidence_scope"] == "sensitivity_or_process"
    alignment = evidence["objective_results"][0]["time_alignment"]
    assert evidence["time_alignment"]["mode"] == "per_metric"
    assert alignment["aligned_time_count"] == 2
    assert alignment["excluded_times"] == [
        "2030-01-01T00:00:00+00:00"
    ]
    result = evidence["objective_results"][0]
    assert result["baseline"] == 10.0
    assert result["candidate"] == 10.5


def test_stable_scripts_run_after_copy_to_new_case_workdir(
    tmp_path: Path,
):
    """Stable scripts must not depend on one Project or Conversation path."""
    for name in ("validate_contract.py", "candidate_comparison.py"):
        shutil.copy2(_SCRIPTS / name, tmp_path / name)
    copied = _load_path(
        "copied_candidate_comparison",
        tmp_path / "candidate_comparison.py",
    )

    evidence = copied.compare(
        _contract(),
        _package("new-baseline", [1.0, 1.0, 1.0]),
        _package("new-candidate", [1.0, 2.0, 2.0]),
    )

    assert evidence["evidence_status"] == "supported"
    assert evidence["generator"]["script_sha256"] == hashlib.sha256(
        (tmp_path / "candidate_comparison.py").read_bytes()
    ).hexdigest()


def test_absolute_and_percent_thresholds_have_distinct_meanings():
    """A threshold value cannot silently switch between units and percent."""
    baseline = _package("run-baseline", [10.0, 10.0, 10.0])
    candidate = _package("run-candidate", [10.0, 10.4, 10.4])

    absolute = _COMPARISON.compare(
        _contract(effect_mode="absolute", effect_value=0.3),
        baseline,
        candidate,
    )
    relative = _COMPARISON.compare(
        _contract(effect_mode="relative_percent", effect_value=5.0),
        baseline,
        candidate,
    )

    assert absolute["evidence_status"] == "supported"
    assert relative["evidence_status"] == "inconclusive"


def test_contract_rejects_ambiguous_threshold_and_dual_role_artifact():
    """The contract must not hide threshold units or reuse assimilation data."""
    contract = _contract(
        evidence_role="assimilated",
    )
    contract["objectives"][0]["minimum_effect"] = {"value": 0.5}
    contract["reference_datasets"].append(
        {
            "id": "reference-2",
            "role": "independent",
            "artifact_id": "artifact-reference-1",
            "variables": ["signal"],
            "metadata": {"unit": "unit-x"},
        }
    )

    report = _VALIDATOR.validate_contract(contract)

    assert not report["valid"]
    assert "minimum_effect.mode" in " ".join(report["errors"])
    assert "cannot be both assimilated" in " ".join(report["errors"])


def test_time_mismatch_and_unit_mismatch_are_invalid_experiments():
    """Technical comparability failures must not become scientific rejection."""
    contract = _contract()
    baseline = _package("run-baseline", [1.0, 1.0, 1.0])
    candidate = _package("run-candidate", [1.0, 2.0, 2.0])
    candidate["records"][-1]["time"] = "2030-01-01T03:00:00Z"

    time_result = _COMPARISON.compare(contract, baseline, candidate)
    assert time_result["evidence_status"] == "invalid_experiment"
    assert "Exact time alignment failed" in " ".join(time_result["errors"])

    candidate = _package("run-candidate", [1.0, 2.0, 2.0])
    candidate["metric_units"]["metrics.signal"] = "wrong-unit"
    unit_result = _COMPARISON.compare(contract, baseline, candidate)
    assert unit_result["evidence_status"] == "invalid_experiment"
    assert "unit mismatch" in unit_result["errors"][0]


def test_exact_alignment_applies_after_frozen_time_window():
    """Extra spin-up records outside the contract window do not invalidate it."""
    contract = _contract()
    contract["comparison"].update(
        {
            "start": "2030-01-01T01:00:00Z",
            "end": "2030-01-01T02:00:00Z",
            "exclude_initial": False,
        }
    )
    baseline = _package("run-baseline", [10.0, 10.0, 10.0])
    candidate = _package("run-candidate", [10.0, 10.5, 10.5])
    candidate["records"] = candidate["records"][1:]

    evidence = _COMPARISON.compare(contract, baseline, candidate)

    assert evidence["evidence_status"] == "supported"
    assert (
        evidence["objective_results"][0]["time_alignment"][
            "aligned_time_count"
        ]
        == 2
    )


def test_each_metric_uses_its_own_available_time_cadence():
    """Sparse outer-domain metrics must not downsample inner-domain metrics."""
    contract = _contract()
    contract["comparison"]["exclude_initial"] = False
    baseline = _package("run-baseline", [10.0, 10.0, 10.0])
    candidate = _package("run-candidate", [10.0, 20.0, 30.0])
    for package in (baseline, candidate):
        del package["records"][1]["metrics"]["protected"]

    evidence = _COMPARISON.compare(contract, baseline, candidate)

    assert evidence["evidence_status"] == "supported"
    objective = evidence["objective_results"][0]
    protected = evidence["protected_metric_results"][0]
    assert objective["time_alignment"]["aligned_time_count"] == 3
    assert protected["time_alignment"]["aligned_time_count"] == 2
    assert objective["candidate"] == 20.0
    assert len(evidence["per_time_deltas"]["objective-signal"]) == 3


def test_naive_timestamp_is_invalid():
    """Every metric timestamp must carry an explicit UTC offset."""
    baseline = _package("run-baseline", [1.0, 1.0, 1.0])
    candidate = _package("run-candidate", [1.0, 2.0, 2.0])
    candidate["records"][1]["time"] = "2030-01-01T01:00:00"

    evidence = _COMPARISON.compare(
        _contract(),
        baseline,
        candidate,
    )

    assert evidence["evidence_status"] == "invalid_experiment"
    assert "UTC offset" in evidence["errors"][0]


def test_mixed_objective_result_is_inconclusive():
    """One improved internal metric cannot hide another neutral objective."""
    contract = _contract()
    contract["objectives"].append(
        {
            "id": "objective-protected-state",
            "metric_path": "metrics.protected",
            "direction": "maximize",
            "aggregation": "mean",
            "evidence_role": "model_internal",
            "unit": "unit-y",
            "scientific_rationale": "This is a second declared response.",
            "success_interpretation": "Only the declared response is tested.",
            "minimum_effect": {
                "mode": "absolute",
                "value": 1.0,
            },
        }
    )

    evidence = _COMPARISON.compare(
        contract,
        _package("run-baseline", [1.0, 1.0, 1.0]),
        _package("run-candidate", [1.0, 2.0, 2.0]),
    )

    assert {
        item["status"] for item in evidence["objective_results"]
    } == {"improved", "neutral"}
    assert evidence["evidence_status"] == "inconclusive"


def test_independent_claim_requires_registered_provenance():
    """Independent skill cannot be claimed from an untraceable data source."""
    contract = _contract(
        evidence_role="independent",
        requires_independent=True,
    )
    baseline = _package("run-baseline", [1.0, 1.0, 1.0])
    candidate = _package("run-candidate", [1.0, 2.0, 2.0])

    missing = _COMPARISON.compare(contract, baseline, candidate)
    assert missing["evidence_status"] == "invalid_experiment"
    assert "registered independent provenance" in missing["errors"][0]

    provenance = [
        {"reference_id": "reference-1", "role": "independent"}
    ]
    baseline["provenance"] = provenance
    candidate["provenance"] = provenance
    traced = _COMPARISON.compare(contract, baseline, candidate)

    assert traced["evidence_status"] == "supported"
    assert traced["evidence_scope"] == "independent_skill"
    assert traced["acceptance_eligible"]


def test_internal_response_cannot_satisfy_independent_acceptance():
    """Model-internal sensitivity may be supported without being acceptable."""
    evidence = _COMPARISON.compare(
        _contract(requires_independent=True),
        _package("run-baseline", [1.0, 1.0, 1.0]),
        _package("run-candidate", [1.0, 2.0, 2.0]),
    )

    assert evidence["evidence_status"] == "supported"
    assert evidence["evidence_scope"] == "sensitivity_or_process"
    assert not evidence["acceptance_eligible"]


def test_internal_sensitivity_never_becomes_quality_acceptance():
    """A detectable internal response is not proof of better simulation."""
    evidence = _COMPARISON.compare(
        _contract(requires_independent=False),
        _package("run-baseline", [1.0, 1.0, 1.0]),
        _package("run-candidate", [1.0, 2.0, 2.0]),
    )

    assert evidence["evidence_status"] == "supported"
    assert evidence["evidence_scope"] == "sensitivity_or_process"
    assert not evidence["acceptance_eligible"]
    assert "better simulation quality" in " ".join(evidence["limitations"])


def test_compare_direction_reports_change_without_calling_it_improvement():
    """Direction-free review may detect change without assigning quality."""
    contract = _contract()
    contract["objectives"][0]["direction"] = "compare"
    evidence = _COMPARISON.compare(
        contract,
        _package("run-baseline", [10.0, 10.0, 10.0]),
        _package("run-candidate", [10.0, 9.0, 9.0]),
    )

    result = evidence["objective_results"][0]
    assert result["status"] == "changed"
    assert evidence["evidence_status"] == "supported"
    assert not evidence["acceptance_eligible"]


def test_generic_executor_cannot_masquerade_as_metric_generator():
    """Ad hoc executor code must be persisted and fingerprinted as a script."""
    baseline = _package("run-baseline", [1.0, 1.0, 1.0])
    candidate = _package("run-candidate", [1.0, 2.0, 2.0])
    baseline["generator"] = {"type": "tool", "name": "execute_python"}

    evidence = _COMPARISON.compare(_contract(), baseline, candidate)

    assert evidence["evidence_status"] == "invalid_experiment"
    assert "generic executor" in " ".join(evidence["errors"])


def test_bundle_gate_checks_cross_file_consistency(tmp_path: Path):
    """A complete, reproducible optimization bundle may close the step."""
    bundle_dir = tmp_path / "comparisons" / "run-candidate"
    bundle_dir.mkdir(parents=True)
    contract = _contract(evaluation_purpose="engineering_constraint")
    baseline_metrics = _package(
        "run-baseline",
        [1.0, 1.0, 1.0],
    )
    candidate_metrics = _package(
        "run-candidate",
        [1.0, 2.0, 2.0],
    )
    evidence = _COMPARISON.compare(
        contract,
        baseline_metrics,
        candidate_metrics,
    )
    hypotheses = {
        "contract_id": contract["contract_id"],
        "hypotheses": [
            {
                "hypothesis_id": "hypothesis-1",
                "problem": "A measurable issue.",
                "evidence_artifact_ids": ["artifact-1"],
                "physical_mechanism": "A testable mechanism.",
                "expected_response": "objective-signal increases.",
                "falsification_condition": "No increase.",
            }
        ],
    }
    run_message = _message(
        "message-confirmation-1",
        "Run this engineering Candidate.",
    )
    final_message = _message(
        "message-final-decision-1",
        "Accept the Candidate.",
    )
    messages = [run_message, final_message]
    experiment = {
        "contract_id": contract["contract_id"],
        "hypothesis_id": "hypothesis-1",
        "user_confirmation": _confirmation(
            run_message["message_id"],
            run_message["content"],
            scope="candidate_execution",
            action="run_candidate",
        ),
        "baseline": {
            "run_id": "run-baseline",
            "config_version_id": "config-run-baseline",
        },
        "candidate": {
            "run_id": "run-candidate",
            "config_version_id": "config-run-candidate",
        },
    }
    copied_script = tmp_path / "candidate_comparison.py"
    copied_validator = tmp_path / "validate_contract.py"
    copied_script.write_bytes(
        (_SCRIPTS / "candidate_comparison.py").read_bytes()
    )
    copied_validator.write_bytes(
        (_SCRIPTS / "validate_contract.py").read_bytes()
    )
    decision = {
        "contract_id": contract["contract_id"],
        "evidence_id": evidence["evidence_id"],
        "evidence_status": evidence["evidence_status"],
        "evidence_scope": evidence["evidence_scope"],
        "decision_basis": "candidate_comparison",
        "simulation_case_id": contract["simulation_case_id"],
        "baseline_run_id": "run-baseline",
        "candidate_run_id": "run-candidate",
        "decision": "accept_candidate",
        "scientific_conclusion": (
            "The declared model-internal objective improved."
        ),
        "limitations": evidence["limitations"],
        "script_paths": [
            str(copied_script),
            str(copied_validator),
        ],
        "artifact_ids": [],
        "user_confirmation": _confirmation(
            final_message["message_id"],
            final_message["content"],
            scope="optimization_decision",
            action="accept_candidate",
        ),
        "document_paths": _document_paths(candidate=True),
    }
    _write_documents(
        bundle_dir,
        decision,
        {
            "evaluation_contract": contract,
            "hypothesis_cards": hypotheses,
            "experiment_plan": experiment,
            "optimization_evidence": evidence,
            "optimization_decision": decision,
            "baseline_metrics": baseline_metrics,
            "candidate_metrics": candidate_metrics,
        },
    )

    report = _BUNDLE.validate_bundle(
        contract,
        hypotheses,
        experiment,
        evidence,
        decision,
        baseline_metrics=baseline_metrics,
        candidate_metrics=candidate_metrics,
        messages=messages,
        base_dir=bundle_dir,
        expected_workdir=tmp_path,
    )

    assert report["valid"]
    assert report["completion_allowed"]

    waiting_decision = {
        **decision,
        "decision": "request_user_decision",
        "user_confirmation_required": True,
    }
    waiting_decision.pop("user_confirmation")
    _write_documents(
        bundle_dir,
        waiting_decision,
        {"optimization_decision": waiting_decision},
    )
    waiting_report = _BUNDLE.validate_bundle(
        contract,
        hypotheses,
        experiment,
        evidence,
        waiting_decision,
        baseline_metrics=baseline_metrics,
        candidate_metrics=candidate_metrics,
        messages=messages,
        base_dir=bundle_dir,
        expected_workdir=tmp_path,
    )
    assert waiting_report["valid"]
    assert not waiting_report["completion_allowed"]
    _write_documents(
        bundle_dir,
        decision,
        {"optimization_decision": decision},
    )

    forged_report = _BUNDLE.validate_bundle(
        contract,
        hypotheses,
        experiment,
        evidence,
        decision,
        baseline_metrics=baseline_metrics,
        candidate_metrics=candidate_metrics,
        messages=[run_message],
        base_dir=bundle_dir,
        expected_workdir=tmp_path,
    )
    assert not forged_report["valid"]
    assert "does not identify exactly one persisted message" in " ".join(
        forged_report["errors"]
    )

    (bundle_dir / "optimization_decision.json").write_bytes(
        "中文决策".encode("gbk")
    )
    encoding_report = _BUNDLE.validate_bundle(
        contract,
        hypotheses,
        experiment,
        evidence,
        decision,
        baseline_metrics=baseline_metrics,
        candidate_metrics=candidate_metrics,
        messages=messages,
        base_dir=bundle_dir,
        expected_workdir=tmp_path,
    )
    assert not encoding_report["valid"]
    assert "not strict UTF-8" in " ".join(encoding_report["errors"])
    _write_documents(
        bundle_dir,
        decision,
        {"optimization_decision": decision},
    )

    changed_contract = {
        **contract,
        "research_goal": "A changed goal after Candidate execution.",
    }
    changed_report = _BUNDLE.validate_bundle(
        changed_contract,
        hypotheses,
        experiment,
        evidence,
        decision,
        baseline_metrics=baseline_metrics,
        candidate_metrics=candidate_metrics,
        messages=messages,
        base_dir=bundle_dir,
        expected_workdir=tmp_path,
    )
    assert not changed_report["valid"]
    assert "contract changed" in " ".join(changed_report["errors"])

    copied_script.write_text(
        copied_script.read_text(encoding="utf-8") + "\n# modified\n",
        encoding="utf-8",
    )
    modified_script_report = _BUNDLE.validate_bundle(
        contract,
        hypotheses,
        experiment,
        evidence,
        decision,
        baseline_metrics=baseline_metrics,
        candidate_metrics=candidate_metrics,
        messages=messages,
        base_dir=bundle_dir,
        expected_workdir=tmp_path,
    )
    assert not modified_script_report["valid"]
    assert "hash does not match" in " ".join(
        modified_script_report["errors"]
    )


def test_lifecycle_identity_anchor_rejects_consistent_aliases(
    tmp_path: Path,
):
    """Cross-file aliases cannot replace persisted lifecycle identities."""
    case_dir = (
        tmp_path
        / ("project_" + "p" * 70)
        / ("conversation_" + "c" * 70)
        / ("simulation_" + "s" * 70)
        / "simulation-case-new"
    )
    expected_workdir = case_dir / "work" / "agent-run-1" / "optimization"
    _BUNDLE._filesystem_path(case_dir / "software_runs").mkdir(parents=True)
    _BUNDLE._filesystem_path(case_dir / "config_versions").mkdir()
    _BUNDLE._filesystem_path(case_dir / "artifacts").mkdir()
    _BUNDLE._filesystem_path(expected_workdir).mkdir(parents=True)
    assert len(str(expected_workdir)) > 260
    _BUNDLE.write_json(
        case_dir / "case.json",
        {"simulation_case_id": "simulation-case-new"},
    )
    artifact_registry = {}
    for role in ("baseline", "candidate"):
        run_id = f"run-{role}"
        config_id = f"config-{run_id}"
        artifact_id = f"artifact-{run_id}"
        _BUNDLE.write_json(
            case_dir / "software_runs" / f"{run_id}.json",
            {
                "software_run_id": run_id,
                "simulation_case_id": "simulation-case-new",
                "software_name": "MODEL-X",
                "lifecycle_status": "completed",
                "config_version_ids": [config_id],
                "output_artifact_ids": [artifact_id],
            },
        )
        _BUNDLE.write_json(
            case_dir / "config_versions" / f"{config_id}.json",
            {
                "config_version_id": config_id,
                "simulation_case_id": "simulation-case-new",
            },
        )
        artifact_registry[artifact_id] = {
            "artifact_id": artifact_id,
            "simulation_case_id": "simulation-case-new",
        }
    _BUNDLE.write_json(
        case_dir / "artifacts" / "registry.json",
        artifact_registry,
    )
    contract = _contract()
    experiment = {
        "baseline": {
            "run_id": "run-baseline",
            "config_version_id": "config-run-baseline",
        },
        "candidate": {
            "run_id": "run-candidate",
            "config_version_id": "config-run-candidate",
        },
    }
    evidence = {
        "baseline_run_id": "run-baseline",
        "baseline_config_version_id": "config-run-baseline",
        "candidate_run_id": "run-candidate",
        "candidate_config_version_id": "config-run-candidate",
    }
    decision = {
        "decision_basis": "candidate_comparison",
        "baseline_run_id": "run-baseline",
        "candidate_run_id": "run-candidate",
    }
    baseline = _package("run-baseline", [1.0, 1.0, 1.0])
    candidate = _package("run-candidate", [1.0, 2.0, 2.0])
    errors: list[str] = []
    warnings: list[str] = []

    _BUNDLE._validate_lifecycle_identity(
        contract,
        experiment,
        evidence,
        decision,
        baseline,
        candidate,
        expected_workdir,
        errors,
        warnings,
    )
    assert not errors

    for value in (
        experiment["baseline"],
        experiment["candidate"],
        evidence,
        decision,
        baseline,
        candidate,
    ):
        for key in list(value):
            if key.endswith("run_id"):
                value[key] = "candA"
            elif key.endswith("config_version_id"):
                value[key] = "cfgA"
    errors = []
    _BUNDLE._validate_lifecycle_identity(
        contract,
        experiment,
        evidence,
        decision,
        baseline,
        candidate,
        expected_workdir,
        errors,
        warnings,
    )

    assert errors
    assert "does not exist in lifecycle records" in " ".join(errors)


def test_lifecycle_identity_accepts_registered_external_sources(
    tmp_path: Path,
):
    """Cross-case reuse must be represented by ExternalRef, not copied IDs."""
    case_dir = tmp_path / "project" / "conversation" / "simulation-case-new"
    expected_workdir = case_dir / "work" / "agent-run-1" / "optimization"
    _BUNDLE._filesystem_path(case_dir / "external_refs").mkdir(parents=True)
    _BUNDLE._filesystem_path(expected_workdir).mkdir(parents=True)
    _BUNDLE.write_json(
        case_dir / "case.json",
        {"simulation_case_id": "simulation-case-new"},
    )

    def external_source(role: str) -> dict:
        run_id = f"run-{role}"
        config_id = f"config-{run_id}"
        artifact_id = f"artifact-{run_id}"
        ref_id = f"eref-{role}"
        source = {
            "external_ref_id": ref_id,
            "source_project_id": "project-source",
            "source_conversation_id": "conversation-source",
            "source_simulation_case_id": "simulation-case-source",
            "software_run_id": run_id,
            "config_version_id": config_id,
            "artifact_ids": [artifact_id],
            "software_name": "MODEL-X",
        }
        _BUNDLE.write_json(
            case_dir / "external_refs" / f"{ref_id}.json",
            {
                "external_ref_id": ref_id,
                "project_id": "project-current",
                "conversation_id": "conversation-current",
                "simulation_case_id": "simulation-case-new",
                "ref_type": "wpagent_software_run",
                "provider": "wpagent",
                "external_id": run_id,
                "uri": "",
                "description": "Reuse a completed run from another case.",
                "metadata": dict(source),
            },
        )
        return source

    baseline_source = external_source("baseline")
    candidate_source = external_source("candidate")
    contract = _contract()
    experiment = {
        "baseline": {
            "run_id": "run-baseline",
            "config_version_id": "config-run-baseline",
            "external_source": baseline_source,
        },
        "candidate": {
            "run_id": "run-candidate",
            "config_version_id": "config-run-candidate",
            "execution_mode": "existing_candidate_run",
            "external_source": candidate_source,
        },
    }
    evidence = {
        "baseline_run_id": "run-baseline",
        "baseline_config_version_id": "config-run-baseline",
        "candidate_run_id": "run-candidate",
        "candidate_config_version_id": "config-run-candidate",
    }
    decision = {
        "decision_basis": "candidate_comparison",
        "baseline_run_id": "run-baseline",
        "candidate_run_id": "run-candidate",
    }
    baseline = _package("run-baseline", [1.0, 1.0, 1.0])
    candidate = _package("run-candidate", [1.0, 2.0, 2.0])
    baseline["external_source"] = baseline_source
    candidate["external_source"] = candidate_source
    errors: list[str] = []
    warnings: list[str] = []

    _BUNDLE._validate_lifecycle_identity(
        contract,
        experiment,
        evidence,
        decision,
        baseline,
        candidate,
        expected_workdir,
        errors,
        warnings,
    )

    assert not errors

    candidate["source_artifact_ids"] = ["artifact-not-covered"]
    _BUNDLE._validate_lifecycle_identity(
        contract,
        experiment,
        evidence,
        decision,
        baseline,
        candidate,
        expected_workdir,
        errors,
        warnings,
    )
    assert "not covered by ExternalRef" in " ".join(errors)


def test_bundle_gate_blocks_accepting_ineligible_evidence(
    tmp_path: Path,
):
    """The final prose cannot overrule an independent-evidence requirement."""
    bundle_dir = tmp_path / "comparisons" / "run-candidate"
    bundle_dir.mkdir(parents=True)
    contract = _contract(requires_independent=True)
    baseline_metrics = _package(
        "run-baseline",
        [1.0, 1.0, 1.0],
    )
    candidate_metrics = _package(
        "run-candidate",
        [1.0, 2.0, 2.0],
    )
    evidence = _COMPARISON.compare(
        contract,
        baseline_metrics,
        candidate_metrics,
    )
    hypotheses = {
        "contract_id": contract["contract_id"],
        "hypotheses": [
            {
                "hypothesis_id": "hypothesis-1",
                "problem": "Problem.",
                "evidence_artifact_ids": ["artifact-1"],
                "physical_mechanism": "Mechanism.",
                "expected_response": "Response.",
                "falsification_condition": "Falsification.",
            }
        ],
    }
    run_message = _message(
        "message-confirmation-1",
        "Run the Candidate.",
    )
    final_message = _message(
        "message-final-decision-1",
        "Accept the Candidate.",
    )
    messages = [run_message, final_message]
    experiment = {
        "contract_id": contract["contract_id"],
        "hypothesis_id": "hypothesis-1",
        "user_confirmation": _confirmation(
            run_message["message_id"],
            run_message["content"],
            scope="candidate_execution",
            action="run_candidate",
        ),
        "baseline": {
            "run_id": "run-baseline",
            "config_version_id": "config-run-baseline",
        },
        "candidate": {
            "run_id": "run-candidate",
            "config_version_id": "config-run-candidate",
        },
    }
    copied_script = tmp_path / "candidate_comparison.py"
    copied_validator = tmp_path / "validate_contract.py"
    copied_script.write_bytes(
        (_SCRIPTS / "candidate_comparison.py").read_bytes()
    )
    copied_validator.write_bytes(
        (_SCRIPTS / "validate_contract.py").read_bytes()
    )
    decision = {
        "contract_id": contract["contract_id"],
        "evidence_id": evidence["evidence_id"],
        "evidence_status": evidence["evidence_status"],
        "evidence_scope": evidence["evidence_scope"],
        "decision_basis": "candidate_comparison",
        "simulation_case_id": contract["simulation_case_id"],
        "baseline_run_id": "run-baseline",
        "candidate_run_id": "run-candidate",
        "decision": "accept_candidate",
        "scientific_conclusion": "Accept despite missing evidence.",
        "limitations": evidence["limitations"],
        "script_paths": [
            str(copied_script),
            str(copied_validator),
        ],
        "user_confirmation": _confirmation(
            final_message["message_id"],
            final_message["content"],
            scope="optimization_decision",
            action="accept_candidate",
        ),
        "document_paths": _document_paths(candidate=True),
    }
    _write_documents(
        bundle_dir,
        decision,
        {
            "evaluation_contract": contract,
            "hypothesis_cards": hypotheses,
            "experiment_plan": experiment,
            "optimization_evidence": evidence,
            "optimization_decision": decision,
            "baseline_metrics": baseline_metrics,
            "candidate_metrics": candidate_metrics,
        },
    )

    report = _BUNDLE.validate_bundle(
        contract,
        hypotheses,
        experiment,
        evidence,
        decision,
        baseline_metrics=baseline_metrics,
        candidate_metrics=candidate_metrics,
        messages=messages,
        base_dir=bundle_dir,
        expected_workdir=tmp_path,
    )

    assert not report["valid"]
    assert "not acceptance-eligible" in " ".join(report["errors"])


def test_baseline_review_can_close_without_fake_candidate_files(
    tmp_path: Path,
):
    """Keeping a satisfactory Baseline is a valid independent branch."""
    contract = _contract()
    hypotheses = {
        "contract_id": contract["contract_id"],
        "hypotheses": [
            {
                "hypothesis_id": "hypothesis-review-1",
                "problem": "A possible but non-blocking improvement.",
                "evidence_artifact_ids": ["artifact-review-1"],
                "physical_mechanism": "A testable mechanism.",
                "expected_response": "A declared response.",
                "falsification_condition": "No declared response.",
            }
        ],
    }
    user_message = _message(
        "message-keep-baseline",
        "Keep the Baseline.",
    )
    decision = {
        "contract_id": contract["contract_id"],
        "simulation_case_id": contract["simulation_case_id"],
        "decision_basis": "baseline_review",
        "decision": "keep_baseline",
        "baseline_run_id": "run-baseline",
        "baseline_review_artifact_ids": ["artifact-review-1"],
        "scientific_conclusion": (
            "The current Baseline satisfies the frozen stopping conditions."
        ),
        "limitations": [],
        "script_paths": [],
        "user_confirmation": _confirmation(
            user_message["message_id"],
            user_message["content"],
            scope="optimization_decision",
            action="keep_baseline",
        ),
        "document_paths": _document_paths(candidate=False),
    }
    _write_documents(
        tmp_path,
        decision,
        {
            "evaluation_contract": contract,
            "hypothesis_cards": hypotheses,
            "optimization_decision": decision,
        },
    )

    report = _BUNDLE.validate_bundle(
        contract,
        hypotheses,
        None,
        None,
        decision,
        messages=[user_message],
        base_dir=tmp_path,
        expected_workdir=tmp_path,
    )

    assert report["valid"]
    assert report["completion_allowed"]


def test_bundle_gate_reads_and_writes_real_windows_long_paths(
    tmp_path: Path,
):
    """The complete gate works in a directory whose files exceed 260 chars."""
    base_dir = (
        tmp_path
        / ("project_" + "p" * 70)
        / ("conversation_" + "c" * 70)
        / ("simulation_" + "s" * 70)
        / "optimization_review"
    )
    filesystem_base = _BUNDLE._filesystem_path(base_dir)
    filesystem_base.mkdir(parents=True)
    assert len(str(base_dir / "optimization_decision.json")) > 260

    contract = _contract()
    hypotheses = {
        "contract_id": contract["contract_id"],
        "hypotheses": [],
    }
    decision = {
        "contract_id": contract["contract_id"],
        "simulation_case_id": contract["simulation_case_id"],
        "decision_basis": "baseline_review",
        "decision": "request_more_evidence",
        "baseline_run_id": "run-baseline",
        "baseline_review_artifact_ids": ["artifact-review-1"],
        "scientific_conclusion": "More evidence is required.",
        "limitations": ["Independent data are not available."],
        "script_paths": ["analysis.py"],
        "document_paths": _document_paths(candidate=False),
    }
    _BUNDLE._filesystem_path(base_dir / "analysis.py").write_text(
        "print('analysis')\n",
        encoding="utf-8",
    )
    _write_documents(
        base_dir,
        decision,
        {
            "evaluation_contract": contract,
            "hypothesis_cards": hypotheses,
            "optimization_decision": decision,
        },
    )

    loaded = _BUNDLE.load_bundle_directory(base_dir)
    report = _BUNDLE.validate_bundle(
        loaded["contract"],
        loaded["hypotheses"],
        loaded["experiment"],
        loaded["evidence"],
        loaded["decision"],
        messages=[],
        base_dir=base_dir,
        expected_workdir=base_dir,
    )
    assert report["valid"], report["errors"]
    assert not report["completion_allowed"]

    report_path = base_dir / "bundle_validation.json"
    _BUNDLE.write_json(report_path, report)
    assert _BUNDLE.load_json(report_path)["valid"] is True


def test_more_evidence_branch_stays_open(tmp_path: Path):
    """A valid request for evidence must not complete the WorkflowStep."""
    contract = _contract()
    hypotheses = {
        "contract_id": contract["contract_id"],
        "hypotheses": [],
    }
    decision = {
        "contract_id": contract["contract_id"],
        "simulation_case_id": contract["simulation_case_id"],
        "decision_basis": "baseline_review",
        "decision": "request_more_evidence",
        "baseline_run_id": "run-baseline",
        "baseline_review_artifact_ids": ["artifact-review-1"],
        "scientific_conclusion": "More evidence is required.",
        "limitations": ["Independent data are not available."],
        "script_paths": [],
        "document_paths": _document_paths(candidate=False),
    }
    _write_documents(
        tmp_path,
        decision,
        {
            "evaluation_contract": contract,
            "hypothesis_cards": hypotheses,
            "optimization_decision": decision,
        },
    )

    report = _BUNDLE.validate_bundle(
        contract,
        hypotheses,
        None,
        None,
        decision,
        messages=[],
        base_dir=tmp_path,
        expected_workdir=tmp_path,
    )

    assert report["valid"]
    assert not report["completion_allowed"]


def test_confirmation_semantics_reject_compare_only_message():
    """A real message cannot authorize an action that it explicitly defers."""
    content = (
        "按照新的 simulation-optimization 标准流程，只比较现有 "
        "Baseline、Candidate A 和 Candidate E，不重跑 WRF，"
        "不替我作出接受或回退决定"
    )
    message = _message("message-compare-only", content)
    errors: list[str] = []

    _BUNDLE._validate_confirmation(
        _confirmation(
            message["message_id"],
            content,
            scope="optimization_decision",
            action="keep_baseline",
        ),
        [message],
        expected_scope="optimization_decision",
        expected_action="keep_baseline",
        prefix="optimization_decision.user_confirmation",
        errors=errors,
    )

    assert any("does not explicitly authorize" in item for item in errors)


def test_confirmation_semantics_accept_explicit_actions():
    """Conservative matching still accepts direct Chinese and English actions."""
    assert _BUNDLE._confirmation_supports_action(
        "好，现在使用方案A",
        "run_candidate",
    )
    assert _BUNDLE._confirmation_supports_action(
        "Accept the Candidate.",
        "accept_candidate",
    )
    assert _BUNDLE._confirmation_supports_action(
        "保留 Baseline。",
        "keep_baseline",
    )
    assert _BUNDLE._confirmation_supports_action(
        "继续下一轮优化。",
        "continue_iteration",
    )
    assert _BUNDLE._confirmation_supports_action(
        "我确认复用已有 Candidate 输出进行离线比较，不重新运行 PALM。",
        "reuse_candidate",
    )


def test_existing_candidate_mode_uses_reuse_confirmation():
    """Offline reuse must not require a fresh Candidate execution approval."""
    experiment = {
        "candidate": {
            "execution_mode": "existing_candidate_run",
        },
    }
    content = "我确认复用已有 Candidate 输出进行离线比较，不重新运行 PALM。"
    message = _message("message-reuse-candidate", content)
    errors: list[str] = []

    expected_scope, expected_action = (
        _BUNDLE._candidate_confirmation_expectation(experiment)
    )
    _BUNDLE._validate_confirmation(
        _confirmation(
            message["message_id"],
            content,
            scope="candidate_reuse",
            action="reuse_candidate",
        ),
        [message],
        expected_scope=expected_scope,
        expected_action=expected_action,
        prefix="experiment_plan.user_confirmation",
        errors=errors,
    )

    assert expected_scope == "candidate_reuse"
    assert expected_action == "reuse_candidate"
    assert errors == []


def test_confirmation_must_reference_message_id_not_compat_id():
    """The bundle gate must not accept frontend compatibility id aliases."""
    content = "我确认复用已有 Candidate 输出进行离线比较。"
    message = {
        **_message("message-real", content),
        "id": "msg_0",
    }
    errors: list[str] = []

    _BUNDLE._validate_confirmation(
        _confirmation(
            "msg_0",
            content,
            scope="candidate_reuse",
            action="reuse_candidate",
        ),
        [message],
        expected_scope="candidate_reuse",
        expected_action="reuse_candidate",
        prefix="experiment_plan.user_confirmation",
        errors=errors,
    )

    assert any("message_id does not identify" in item for item in errors)


def test_confirmation_semantics_ignores_benign_negation_contexts():
    """Scientific guardrails must not be confused with refusing the action."""
    assert _BUNDLE._confirmation_supports_action(
        "我确认运行 Candidate，保持物理参数不变，只调整输出频率。",
        "run_candidate",
    )
    assert _BUNDLE._confirmation_supports_action(
        "证据不足以替代 Baseline，所以我确认 keep_baseline。",
        "keep_baseline",
    )
    assert _BUNDLE._confirmation_supports_action(
        "我确认 keep_baseline，不继续新的 Candidate 迭代。",
        "keep_baseline",
    )


def test_request_user_decision_is_valid_but_non_terminal(tmp_path: Path):
    """A comparison may be valid while the WorkflowStep waits for the user."""
    contract = _contract()
    hypotheses = {
        "contract_id": contract["contract_id"],
        "hypotheses": [],
    }
    decision = {
        "contract_id": contract["contract_id"],
        "simulation_case_id": contract["simulation_case_id"],
        "decision_basis": "baseline_review",
        "decision": "request_user_decision",
        "baseline_run_id": "run-baseline",
        "baseline_review_artifact_ids": ["artifact-review-1"],
        "scientific_conclusion": "The review is ready for a user decision.",
        "limitations": [],
        "script_paths": [],
        "user_confirmation_required": True,
        "document_paths": _document_paths(candidate=False),
    }
    _write_documents(
        tmp_path,
        decision,
        {
            "evaluation_contract": contract,
            "hypothesis_cards": hypotheses,
            "optimization_decision": decision,
        },
    )

    report = _BUNDLE.validate_bundle(
        contract,
        hypotheses,
        None,
        None,
        decision,
        messages=[],
        base_dir=tmp_path,
        expected_workdir=tmp_path,
    )

    assert report["valid"]
    assert not report["completion_allowed"]


def test_request_user_decision_rejects_confirmed_record(tmp_path: Path):
    """Waiting for the user cannot carry a fabricated confirmed decision."""
    contract = _contract()
    hypotheses = {
        "contract_id": contract["contract_id"],
        "hypotheses": [],
    }
    decision = {
        "contract_id": contract["contract_id"],
        "simulation_case_id": contract["simulation_case_id"],
        "decision_basis": "baseline_review",
        "decision": "request_user_decision",
        "baseline_run_id": "run-baseline",
        "baseline_review_artifact_ids": ["artifact-review-1"],
        "scientific_conclusion": "The review is ready for a user decision.",
        "limitations": [],
        "script_paths": [],
        "user_confirmation_required": True,
        "user_confirmation": {"status": "confirmed"},
        "document_paths": _document_paths(candidate=False),
    }
    _write_documents(
        tmp_path,
        decision,
        {
            "evaluation_contract": contract,
            "hypothesis_cards": hypotheses,
            "optimization_decision": decision,
        },
    )

    report = _BUNDLE.validate_bundle(
        contract,
        hypotheses,
        None,
        None,
        decision,
        messages=[],
        base_dir=tmp_path,
        expected_workdir=tmp_path,
    )

    assert not report["valid"]
    assert "must not contain a confirmed" in " ".join(report["errors"])
