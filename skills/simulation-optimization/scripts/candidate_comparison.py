"""Deterministic, model-agnostic Baseline/Candidate evidence comparison."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import statistics
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCRIPT_VERSION = "2.1"
EVIDENCE_STATUSES = {
    "supported",
    "rejected",
    "inconclusive",
    "invalid_experiment",
}
GENERIC_EXECUTORS = {"execute_python", "ssh_execute", "bash", "python"}


def load_json(path: str | Path) -> dict[str, Any]:
    """Load a JSON object."""
    with Path(path).open("r", encoding="utf-8") as file:
        value = json.load(file)
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def write_json(path: str | Path, value: dict[str, Any]) -> None:
    """Write a JSON object with stable formatting."""
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2)


def _script_hash() -> str:
    """Return the SHA-256 fingerprint of this exact script."""
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def _json_hash(value: dict[str, Any]) -> str:
    """Hash canonical JSON so frozen inputs cannot change after comparison."""
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _validator_hash() -> str | None:
    """Return the sibling contract validator fingerprint."""
    path = Path(__file__).with_name("validate_contract.py")
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _contract_validator():
    """Load the sibling contract validator without relying on sys.path."""
    path = Path(__file__).with_name("validate_contract.py")
    if not path.exists():
        raise FileNotFoundError(
            "validate_contract.py must be copied beside "
            "candidate_comparison.py"
        )
    spec = importlib.util.spec_from_file_location(
        "simulation_optimization_validate_contract",
        path,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load validate_contract.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.validate_contract


def _invalid(
    contract: dict[str, Any],
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    errors: list[str],
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    """Build an invalid-experiment evidence object."""
    return {
        "schema_version": "1.0",
        "evidence_id": f"evidence_{uuid.uuid4().hex[:12]}",
        "contract_id": contract.get("contract_id"),
        "simulation_case_id": contract.get("simulation_case_id"),
        "baseline_run_id": baseline.get("run_id"),
        "candidate_run_id": candidate.get("run_id"),
        "evidence_status": "invalid_experiment",
        "evidence_scope": "mixed",
        "acceptance_eligible": False,
        "errors": errors,
        "warnings": warnings or [],
        "generator": {
            "script": "candidate_comparison.py",
            "script_version": SCRIPT_VERSION,
            "script_sha256": _script_hash(),
            "validator_script": "validate_contract.py",
            "validator_sha256": _validator_hash(),
        },
        "contract_sha256": _json_hash(contract),
    }


def _read_path(value: Any, path: str) -> Any:
    """Read a dotted path from nested dictionaries."""
    current = value
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            raise KeyError(path)
        current = current[part]
    return current


def _finite_number(value: Any, path: str) -> float:
    """Convert a value to a finite float."""
    if isinstance(value, bool):
        raise ValueError(f"{path} must be numeric")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{path} must be finite")
    return number


def _parse_time(value: Any) -> datetime:
    """Parse one normalized ISO-8601 timestamp."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("time value must be a non-empty ISO-8601 string")
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(
            f"time value is not normalized ISO-8601: {value}"
        ) from exc
    if parsed.tzinfo is None:
        raise ValueError(
            f"time value must include a UTC offset or Z suffix: {value}"
        )
    return parsed.astimezone(timezone.utc)


def _index_records(
    package: dict[str, Any],
    time_key: str,
    package_name: str,
) -> dict[str, dict[str, Any]]:
    """Index records by normalized timestamps."""
    records = package.get("records")
    if not isinstance(records, list) or not records:
        raise ValueError(f"{package_name}.records must be a non-empty array")
    indexed: dict[str, dict[str, Any]] = {}
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError(
                f"{package_name}.records[{index}] must be an object"
            )
        raw_time = record.get(time_key)
        parsed = _parse_time(raw_time)
        key = parsed.isoformat()
        if key in indexed:
            raise ValueError(
                f"{package_name} contains duplicate time: {raw_time}"
            )
        indexed[key] = record
    return indexed


def _times_in_window(
    records: dict[str, dict[str, Any]],
    comparison: dict[str, Any],
) -> set[str]:
    """Return timestamps inside the frozen evaluation window."""
    start = (
        _parse_time(comparison["start"]).isoformat()
        if comparison.get("start")
        else None
    )
    end = (
        _parse_time(comparison["end"]).isoformat()
        if comparison.get("end")
        else None
    )
    return {
        timestamp
        for timestamp in records
        if (start is None or timestamp >= start)
        and (end is None or timestamp <= end)
    }


def _metric_times_in_window(
    records: dict[str, dict[str, Any]],
    comparison: dict[str, Any],
    metric_path: str,
) -> set[str]:
    """Return windowed timestamps that actually contain one metric."""
    available: set[str] = set()
    for timestamp in _times_in_window(records, comparison):
        try:
            _read_path(records[timestamp], metric_path)
        except KeyError:
            continue
        available.add(timestamp)
    return available


def _align_metric_times(
    baseline_records: dict[str, dict[str, Any]],
    candidate_records: dict[str, dict[str, Any]],
    comparison: dict[str, Any],
    metric_path: str,
) -> tuple[list[str], dict[str, Any]]:
    """Align one metric without reducing unrelated metrics to its cadence."""
    baseline_times = _metric_times_in_window(
        baseline_records,
        comparison,
        metric_path,
    )
    candidate_times = _metric_times_in_window(
        candidate_records,
        comparison,
        metric_path,
    )
    if (
        comparison["alignment"] == "exact"
        and baseline_times != candidate_times
    ):
        raise ValueError(
            f"Exact time alignment failed for {metric_path}; "
            f"baseline_only={sorted(baseline_times - candidate_times)}; "
            f"candidate_only={sorted(candidate_times - baseline_times)}"
        )
    aligned_times = sorted(baseline_times & candidate_times)
    excluded_times: list[str] = []
    if comparison["exclude_initial"] and aligned_times:
        excluded_times.append(aligned_times.pop(0))
    minimum = comparison["minimum_common_times"]
    if len(aligned_times) < minimum:
        raise ValueError(
            f"Insufficient comparable times for {metric_path} after "
            f"filtering: {len(aligned_times)} < {minimum}"
        )
    return aligned_times, {
        "metric_path": metric_path,
        "alignment_policy": comparison["alignment"],
        "exclude_initial": comparison["exclude_initial"],
        "excluded_times": excluded_times,
        "baseline_available_count": len(baseline_times),
        "candidate_available_count": len(candidate_times),
        "aligned_time_count": len(aligned_times),
        "start": aligned_times[0],
        "end": aligned_times[-1],
    }


def _aggregate(values: list[float], mode: str) -> float:
    """Aggregate a complete aligned metric series."""
    if not values:
        raise ValueError("Cannot aggregate an empty metric series")
    if mode == "mean":
        return statistics.fmean(values)
    if mode == "median":
        return statistics.median(values)
    if mode == "min":
        return min(values)
    if mode == "max":
        return max(values)
    if mode == "final":
        return values[-1]
    raise ValueError(f"Unsupported aggregation: {mode}")


def _metric_series(
    records: dict[str, dict[str, Any]],
    times: list[str],
    metric_path: str,
) -> list[float]:
    """Read one metric series from aligned records."""
    return [
        _finite_number(
            _read_path(records[timestamp], metric_path),
            metric_path,
        )
        for timestamp in times
    ]


def _verify_unit(
    package: dict[str, Any],
    metric_path: str,
    expected_unit: str,
    package_name: str,
) -> None:
    """Require explicit metric units and exact agreement with the contract."""
    units = package.get("metric_units")
    if not isinstance(units, dict):
        raise ValueError(f"{package_name}.metric_units must be an object")
    actual = units.get(metric_path)
    if actual != expected_unit:
        raise ValueError(
            f"{package_name} unit mismatch for {metric_path}: "
            f"expected {expected_unit!r}, got {actual!r}"
        )


def _verify_provenance(
    package: dict[str, Any],
    role: str,
    references: list[dict[str, Any]],
    package_name: str,
) -> None:
    """Require objective evidence to reference a registered data source."""
    if role == "model_internal":
        return
    allowed_ids = {
        item["id"]
        for item in references
        if item.get("role") == role
    }
    provenance = package.get("provenance")
    if not isinstance(provenance, list):
        raise ValueError(f"{package_name}.provenance must be an array")
    matched = any(
        isinstance(item, dict)
        and item.get("role") == role
        and item.get("reference_id") in allowed_ids
        for item in provenance
    )
    if not matched:
        raise ValueError(
            f"{package_name} lacks registered {role} provenance"
        )


def _objective_result(
    objective: dict[str, Any],
    baseline_values: list[float],
    candidate_values: list[float],
) -> dict[str, Any]:
    """Evaluate one objective using explicit threshold units."""
    baseline_value = _aggregate(
        baseline_values,
        objective["aggregation"],
    )
    candidate_value = _aggregate(
        candidate_values,
        objective["aggregation"],
    )
    raw_delta = candidate_value - baseline_value
    direction = objective["direction"]
    if direction == "minimize":
        absolute_improvement = baseline_value - candidate_value
        denominator = abs(baseline_value)
    elif direction == "maximize":
        absolute_improvement = candidate_value - baseline_value
        denominator = abs(baseline_value)
    elif direction == "target":
        target = float(objective["target_value"])
        baseline_error = abs(baseline_value - target)
        candidate_error = abs(candidate_value - target)
        absolute_improvement = baseline_error - candidate_error
        denominator = baseline_error
    else:
        absolute_improvement = abs(raw_delta)
        denominator = abs(baseline_value)

    relative_improvement = (
        absolute_improvement / denominator * 100.0
        if denominator > 0
        else None
    )
    threshold = objective["minimum_effect"]
    effect_value = (
        absolute_improvement
        if threshold["mode"] == "absolute"
        else relative_improvement
    )
    if effect_value is None:
        status = "neutral" if absolute_improvement == 0 else "inconclusive"
    elif direction == "compare" and effect_value > float(threshold["value"]):
        status = "changed"
    elif direction == "compare":
        status = "neutral"
    elif effect_value > float(threshold["value"]):
        status = "improved"
    elif effect_value < -float(threshold["value"]):
        status = "degraded"
    else:
        status = "neutral"

    return {
        "objective_id": objective["id"],
        "metric_path": objective["metric_path"],
        "unit": objective["unit"],
        "direction": direction,
        "aggregation": objective["aggregation"],
        "evidence_role": objective["evidence_role"],
        "baseline": baseline_value,
        "candidate": candidate_value,
        "raw_delta": raw_delta,
        "absolute_improvement": absolute_improvement,
        "relative_improvement_percent": relative_improvement,
        "minimum_effect": threshold,
        "status": status,
    }


def _protected_result(
    protected: dict[str, Any],
    baseline_values: list[float],
    candidate_values: list[float],
) -> dict[str, Any]:
    """Evaluate one protected metric."""
    baseline_value = _aggregate(
        baseline_values,
        protected["aggregation"],
    )
    candidate_value = _aggregate(
        candidate_values,
        protected["aggregation"],
    )
    raw_delta = candidate_value - baseline_value
    relative_delta = (
        raw_delta / abs(baseline_value) * 100.0
        if baseline_value != 0
        else None
    )
    mode = protected["mode"]
    if mode == "max_absolute_change":
        degradation = abs(raw_delta)
    elif mode == "max_relative_change":
        degradation = (
            abs(relative_delta)
            if relative_delta is not None
            else float("inf")
        )
    elif mode == "max_increase":
        degradation = max(0.0, raw_delta)
    else:
        degradation = max(0.0, -raw_delta)
    return {
        "protected_metric_id": protected["id"],
        "metric_path": protected["metric_path"],
        "unit": protected["unit"],
        "mode": mode,
        "aggregation": protected["aggregation"],
        "baseline": baseline_value,
        "candidate": candidate_value,
        "raw_delta": raw_delta,
        "relative_delta_percent": relative_delta,
        "degradation": degradation,
        "threshold": float(protected["threshold"]),
        "passed": degradation <= float(protected["threshold"]),
    }


def _scope(roles: set[str]) -> str:
    """Classify the strongest scientific scope supported by objectives."""
    if roles and roles <= {"independent", "held_out"}:
        return "independent_skill"
    if roles and roles <= {"assimilated"}:
        return "assimilation_fit"
    if roles and roles <= {"model_internal"}:
        return "sensitivity_or_process"
    return "mixed"


def compare(
    contract: dict[str, Any],
    baseline: dict[str, Any],
    candidate: dict[str, Any],
) -> dict[str, Any]:
    """Generate deterministic optimization evidence."""
    warnings: list[str] = []
    try:
        validation = _contract_validator()(contract)
    except Exception as exc:
        return _invalid(
            contract,
            baseline,
            candidate,
            [f"Cannot validate evaluation contract: {exc}"],
        )
    if not validation["valid"]:
        return _invalid(
            contract,
            baseline,
            candidate,
            [
                f"Invalid evaluation contract: {message}"
                for message in validation["errors"]
            ],
            validation["warnings"],
        )
    warnings.extend(validation["warnings"])

    metadata_errors: list[str] = []
    for name, package in (
        ("baseline", baseline),
        ("candidate", candidate),
    ):
        if package.get("schema_version") != "1.0":
            metadata_errors.append(f"{name}.schema_version must be 1.0")
        if package.get("simulation_case_id") != contract.get(
            "simulation_case_id"
        ):
            metadata_errors.append(
                f"{name}.simulation_case_id does not match contract"
            )
        if package.get("model") != contract.get("target_model"):
            metadata_errors.append(
                f"{name}.model does not match contract.target_model"
            )
        for field in ("run_id", "config_version_id"):
            if not isinstance(package.get(field), str) or not package[field]:
                metadata_errors.append(f"{name}.{field} must be non-empty")
        source_ids = package.get("source_artifact_ids")
        if not isinstance(source_ids, list) or not source_ids:
            metadata_errors.append(
                f"{name}.source_artifact_ids must be non-empty"
            )
        generator = package.get("generator")
        if not isinstance(generator, dict):
            metadata_errors.append(f"{name}.generator must be an object")
        elif generator.get("type") not in {"tool", "script"}:
            metadata_errors.append(
                f"{name}.generator.type must be tool or script"
            )
        elif not isinstance(generator.get("name"), str) or not generator[
            "name"
        ]:
            metadata_errors.append(
                f"{name}.generator.name must be non-empty"
            )
        elif (
            generator.get("type") == "tool"
            and generator.get("name") in GENERIC_EXECUTORS
        ):
            metadata_errors.append(
                f"{name}.generator cannot identify generic executor "
                f"{generator.get('name')} as a deterministic metric tool; "
                "save the metric code as a script and record its SHA-256"
            )
        elif (
            generator.get("type") == "script"
            and not isinstance(generator.get("script_sha256"), str)
        ):
            metadata_errors.append(
                f"{name}.generator.script_sha256 is required for scripts"
            )
    if baseline.get("run_id") == candidate.get("run_id"):
        metadata_errors.append(
            "baseline.run_id and candidate.run_id must be different"
        )
    if metadata_errors:
        return _invalid(
            contract,
            baseline,
            candidate,
            metadata_errors,
            warnings,
        )

    constraint_results: list[dict[str, Any]] = []
    rejected_by_constraint = False
    constraint_errors: list[str] = []
    for constraint in contract.get("hard_constraints", []):
        for package_name, package in (
            ("baseline", baseline),
            ("candidate", candidate),
        ):
            try:
                actual = _read_path(package, constraint["check_path"])
            except KeyError:
                constraint_errors.append(
                    f"{package_name} is missing hard constraint check "
                    f"{constraint['check_path']}"
                )
                continue
            passed = actual == constraint["required_value"]
            result = {
                "constraint_id": constraint["id"],
                "package": package_name,
                "actual": actual,
                "required": constraint["required_value"],
                "on_failure": constraint["on_failure"],
                "passed": passed,
            }
            constraint_results.append(result)
            if not passed:
                if (
                    package_name == "baseline"
                    or constraint["on_failure"] == "invalid_experiment"
                ):
                    constraint_errors.append(
                        f"{package_name} failed hard constraint "
                        f"{constraint['id']}"
                    )
                else:
                    rejected_by_constraint = True
    if constraint_errors:
        evidence = _invalid(
            contract,
            baseline,
            candidate,
            constraint_errors,
            warnings,
        )
        evidence["hard_constraint_results"] = constraint_results
        return evidence

    comparison = contract["comparison"]
    time_key = comparison["time_key"]
    try:
        baseline_records = _index_records(
            baseline,
            time_key,
            "baseline",
        )
        candidate_records = _index_records(
            candidate,
            time_key,
            "candidate",
        )
    except (TypeError, ValueError) as exc:
        return _invalid(
            contract,
            baseline,
            candidate,
            [str(exc)],
            warnings,
        )

    objective_results: list[dict[str, Any]] = []
    protected_results: list[dict[str, Any]] = []
    per_time_deltas: dict[str, list[dict[str, Any]]] = {}
    metric_alignments: dict[str, dict[str, Any]] = {}
    try:
        for objective in contract["objectives"]:
            path = objective["metric_path"]
            aligned_times, alignment = _align_metric_times(
                baseline_records,
                candidate_records,
                comparison,
                path,
            )
            _verify_provenance(
                baseline,
                objective["evidence_role"],
                contract.get("reference_datasets", []),
                "baseline",
            )
            _verify_provenance(
                candidate,
                objective["evidence_role"],
                contract.get("reference_datasets", []),
                "candidate",
            )
            _verify_unit(baseline, path, objective["unit"], "baseline")
            _verify_unit(candidate, path, objective["unit"], "candidate")
            baseline_values = _metric_series(
                baseline_records,
                aligned_times,
                path,
            )
            candidate_values = _metric_series(
                candidate_records,
                aligned_times,
                path,
            )
            objective_result = _objective_result(
                objective,
                baseline_values,
                candidate_values,
            )
            objective_result["time_alignment"] = alignment
            objective_results.append(objective_result)
            metric_alignments[objective["id"]] = alignment
            per_time_deltas[objective["id"]] = [
                {
                    "time": timestamp,
                    "baseline": baseline_value,
                    "candidate": candidate_value,
                    "raw_delta": candidate_value - baseline_value,
                }
                for timestamp, baseline_value, candidate_value in zip(
                    aligned_times,
                    baseline_values,
                    candidate_values,
                )
            ]

        for protected in contract.get("protected_metrics", []):
            path = protected["metric_path"]
            aligned_times, alignment = _align_metric_times(
                baseline_records,
                candidate_records,
                comparison,
                path,
            )
            _verify_unit(baseline, path, protected["unit"], "baseline")
            _verify_unit(candidate, path, protected["unit"], "candidate")
            protected_result = _protected_result(
                protected,
                _metric_series(
                    baseline_records,
                    aligned_times,
                    path,
                ),
                _metric_series(
                    candidate_records,
                    aligned_times,
                    path,
                ),
            )
            protected_result["time_alignment"] = alignment
            protected_results.append(protected_result)
            metric_alignments[protected["id"]] = alignment
    except (KeyError, TypeError, ValueError) as exc:
        return _invalid(
            contract,
            baseline,
            candidate,
            [f"Metric comparison failed: {exc}"],
            warnings,
        )

    objective_statuses = {
        result["status"] for result in objective_results
    }
    protection_failed = any(
        not result["passed"] for result in protected_results
    )
    if rejected_by_constraint or protection_failed:
        evidence_status = "rejected"
    elif objective_statuses in ({"improved"}, {"changed"}):
        evidence_status = "supported"
    elif objective_statuses == {"degraded"}:
        evidence_status = "rejected"
    else:
        evidence_status = "inconclusive"
    assert evidence_status in EVIDENCE_STATUSES

    roles = {
        result["evidence_role"] for result in objective_results
    }
    evidence_scope = _scope(roles)
    requires_independent = contract[
        "acceptance_requires_independent_evidence"
    ]
    evaluation_purpose = contract["evaluation_purpose"]
    independent_acceptance = evidence_scope == "independent_skill"
    engineering_acceptance = (
        evaluation_purpose == "engineering_constraint"
        and evidence_scope == "sensitivity_or_process"
    )
    acceptance_eligible = (
        evidence_status == "supported"
        and (independent_acceptance or engineering_acceptance)
        and (not requires_independent or independent_acceptance)
    )
    limitations: list[str] = []
    if evidence_scope == "assimilation_fit":
        limitations.append(
            "Objectives use assimilated data and do not establish "
            "independent predictive skill"
        )
    elif evidence_scope == "sensitivity_or_process":
        limitations.append(
            "Objectives use model-internal evidence and establish only "
            "sensitivity or process response"
        )
        if evaluation_purpose != "engineering_constraint":
            limitations.append(
                "Model-internal response does not establish better "
                "simulation quality and cannot by itself justify Candidate "
                "acceptance"
            )
    elif evidence_scope == "mixed":
        limitations.append(
            "Objectives mix evidence roles; interpret each result within "
            "its own data scope"
        )
    if (
        evidence_status == "supported"
        and requires_independent
        and not acceptance_eligible
    ):
        limitations.append(
            "Contract requires independent evidence before Candidate "
            "acceptance"
        )

    return {
        "schema_version": "1.0",
        "evidence_id": f"evidence_{uuid.uuid4().hex[:12]}",
        "contract_id": contract["contract_id"],
        "simulation_case_id": contract["simulation_case_id"],
        "baseline_run_id": baseline["run_id"],
        "baseline_config_version_id": baseline["config_version_id"],
        "candidate_run_id": candidate["run_id"],
        "candidate_config_version_id": candidate["config_version_id"],
        "input_packages": {
            "baseline": {
                "package_sha256": _json_hash(baseline),
                "source_artifact_ids": baseline["source_artifact_ids"],
                "generator": baseline["generator"],
            },
            "candidate": {
                "package_sha256": _json_hash(candidate),
                "source_artifact_ids": candidate["source_artifact_ids"],
                "generator": candidate["generator"],
            },
        },
        "evidence_status": evidence_status,
        "evidence_scope": evidence_scope,
        "acceptance_eligible": acceptance_eligible,
        "evaluation_purpose": evaluation_purpose,
        "time_alignment": {
            "mode": "per_metric",
            "alignment_policy": comparison["alignment"],
            "metrics": metric_alignments,
        },
        "hard_constraint_results": constraint_results,
        "objective_results": objective_results,
        "protected_metric_results": protected_results,
        "per_time_deltas": per_time_deltas,
        "limitations": limitations,
        "errors": [],
        "warnings": warnings,
        "generator": {
            "script": "candidate_comparison.py",
            "script_version": SCRIPT_VERSION,
            "script_sha256": _script_hash(),
            "validator_script": "validate_contract.py",
            "validator_sha256": _validator_hash(),
        },
        "contract_sha256": _json_hash(contract),
    }


def main() -> None:
    """Compare one Baseline and Candidate using a frozen contract."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--contract", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    evidence = compare(
        load_json(args.contract),
        load_json(args.baseline),
        load_json(args.candidate),
    )
    write_json(args.output, evidence)
    print(json.dumps(evidence, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
