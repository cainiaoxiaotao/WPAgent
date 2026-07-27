"""Validate a model-agnostic simulation optimization evaluation contract."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "1.0"
AGGREGATIONS = {"mean", "median", "min", "max", "final"}
ALIGNMENT_MODES = {"exact", "intersection"}
EVIDENCE_ROLES = {
    "assimilated",
    "independent",
    "held_out",
    "model_internal",
}
EVALUATION_PURPOSES = {
    "predictive_skill",
    "assimilation_fit",
    "process_diagnosis",
    "sensitivity_analysis",
    "engineering_constraint",
}
OBJECTIVE_DIRECTIONS = {"minimize", "maximize", "target", "compare"}
EFFECT_MODES = {"absolute", "relative_percent"}
PROTECTION_MODES = {
    "max_absolute_change",
    "max_relative_change",
    "max_increase",
    "max_decrease",
}
CONSTRAINT_FAILURES = {"invalid_experiment", "rejected"}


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


def _text(value: Any) -> str:
    """Return a stripped string, or an empty string for non-strings."""
    return value.strip() if isinstance(value, str) else ""


def _number(value: Any) -> bool:
    """Return whether a value is a finite non-boolean number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return value == value and value not in (float("inf"), float("-inf"))


def _timestamp(value: Any) -> datetime | None:
    """Parse an optional timezone-aware ISO-8601 timestamp."""
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp must be a non-empty string")
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a UTC offset or Z suffix")
    return parsed.astimezone(timezone.utc)


def _unique_ids(
    items: Any,
    field_name: str,
    collection_name: str,
    errors: list[str],
) -> list[dict[str, Any]]:
    """Validate a list of objects with unique non-empty identifiers."""
    if not isinstance(items, list):
        errors.append(f"{collection_name} must be an array")
        return []
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"{collection_name}[{index}] must be an object")
            continue
        item_id = _text(item.get(field_name))
        if not item_id:
            errors.append(
                f"{collection_name}[{index}].{field_name} must be non-empty"
            )
        elif item_id in seen:
            errors.append(
                f"{collection_name} contains duplicate {field_name}: {item_id}"
            )
        seen.add(item_id)
        normalized.append(item)
    return normalized


def validate_contract(
    contract: dict[str, Any],
    *,
    require_frozen: bool = True,
) -> dict[str, Any]:
    """Return deterministic validation errors and warnings."""
    errors: list[str] = []
    warnings: list[str] = []

    if contract.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}")
    for field in (
        "contract_id",
        "simulation_case_id",
        "target_model",
        "research_goal",
    ):
        if not _text(contract.get(field)):
            errors.append(f"{field} must be a non-empty string")
    purpose = contract.get("evaluation_purpose")
    if purpose not in EVALUATION_PURPOSES:
        errors.append(
            "evaluation_purpose must be predictive_skill, assimilation_fit, "
            "process_diagnosis, sensitivity_analysis, or "
            "engineering_constraint"
        )
    status = contract.get("status")
    if status not in {"draft", "frozen"}:
        errors.append("status must be draft or frozen")
    elif require_frozen and status != "frozen":
        errors.append("status must be frozen before Candidate comparison")

    comparison = contract.get("comparison")
    if not isinstance(comparison, dict):
        errors.append("comparison must be an object")
        comparison = {}
    if not _text(comparison.get("time_key")):
        errors.append("comparison.time_key must be a non-empty string")
    if comparison.get("alignment") not in ALIGNMENT_MODES:
        errors.append(
            "comparison.alignment must be exact or intersection"
        )
    minimum_times = comparison.get("minimum_common_times")
    if (
        isinstance(minimum_times, bool)
        or not isinstance(minimum_times, int)
        or minimum_times < 1
    ):
        errors.append(
            "comparison.minimum_common_times must be a positive integer"
        )
    if not isinstance(comparison.get("exclude_initial"), bool):
        errors.append("comparison.exclude_initial must be boolean")
    try:
        start = _timestamp(comparison.get("start"))
        end = _timestamp(comparison.get("end"))
        if start is not None and end is not None and start >= end:
            errors.append("comparison.start must be earlier than comparison.end")
    except ValueError as exc:
        errors.append(f"comparison time window is invalid: {exc}")

    references = _unique_ids(
        contract.get("reference_datasets", []),
        "id",
        "reference_datasets",
        errors,
    )
    reference_roles: set[str] = set()
    artifact_roles: dict[str, set[str]] = {}
    for index, reference in enumerate(references):
        role = reference.get("role")
        if role not in EVIDENCE_ROLES:
            errors.append(
                f"reference_datasets[{index}].role is invalid: {role}"
            )
        else:
            reference_roles.add(role)
        if not isinstance(reference.get("variables"), list):
            errors.append(
                f"reference_datasets[{index}].variables must be an array"
            )
        artifact_id = _text(reference.get("artifact_id"))
        source_path = _text(reference.get("path"))
        if not artifact_id and not source_path:
            errors.append(
                f"reference_datasets[{index}] must provide artifact_id or path"
            )
        if artifact_id and role in EVIDENCE_ROLES:
            artifact_roles.setdefault(artifact_id, set()).add(role)
        if not _text(reference.get("metadata_path")) and not isinstance(
            reference.get("metadata"),
            dict,
        ):
            errors.append(
                f"reference_datasets[{index}] must provide metadata_path "
                "or embedded metadata"
            )
    for artifact_id, roles in artifact_roles.items():
        if "assimilated" in roles and (
            "independent" in roles or "held_out" in roles
        ):
            errors.append(
                f"Artifact {artifact_id} cannot be both assimilated and "
                "independent/held_out"
            )

    objectives = _unique_ids(
        contract.get("objectives"),
        "id",
        "objectives",
        errors,
    )
    if not objectives:
        errors.append("objectives must contain at least one objective")
    for index, objective in enumerate(objectives):
        prefix = f"objectives[{index}]"
        for field in (
            "metric_path",
            "unit",
            "scientific_rationale",
            "success_interpretation",
        ):
            if not _text(objective.get(field)):
                errors.append(f"{prefix}.{field} must be non-empty")
        direction = objective.get("direction")
        if direction not in OBJECTIVE_DIRECTIONS:
            errors.append(f"{prefix}.direction is invalid: {direction}")
        if objective.get("aggregation") not in AGGREGATIONS:
            errors.append(
                f"{prefix}.aggregation is invalid: "
                f"{objective.get('aggregation')}"
            )
        role = objective.get("evidence_role")
        if role not in EVIDENCE_ROLES:
            errors.append(f"{prefix}.evidence_role is invalid: {role}")
        elif role != "model_internal" and role not in reference_roles:
            errors.append(
                f"{prefix}.evidence_role={role} has no matching "
                "reference_datasets entry"
            )
        minimum_effect = objective.get("minimum_effect")
        if not isinstance(minimum_effect, dict):
            errors.append(f"{prefix}.minimum_effect must be an object")
        else:
            if minimum_effect.get("mode") not in EFFECT_MODES:
                errors.append(
                    f"{prefix}.minimum_effect.mode must be absolute "
                    "or relative_percent"
                )
            value = minimum_effect.get("value")
            if not _number(value) or float(value) < 0:
                errors.append(
                    f"{prefix}.minimum_effect.value must be non-negative"
                )
        if direction == "target" and not _number(
            objective.get("target_value")
        ):
            errors.append(
                f"{prefix}.target_value is required for target direction"
            )
        if direction == "compare" and "target_value" in objective:
            warnings.append(
                f"{prefix}.target_value is ignored for compare direction"
            )

    constraints = _unique_ids(
        contract.get("hard_constraints", []),
        "id",
        "hard_constraints",
        errors,
    )
    for index, constraint in enumerate(constraints):
        prefix = f"hard_constraints[{index}]"
        if not _text(constraint.get("check_path")):
            errors.append(f"{prefix}.check_path must be non-empty")
        if "required_value" not in constraint:
            errors.append(f"{prefix}.required_value is required")
        if constraint.get("on_failure") not in CONSTRAINT_FAILURES:
            errors.append(
                f"{prefix}.on_failure must be invalid_experiment or rejected"
            )

    protected_metrics = _unique_ids(
        contract.get("protected_metrics", []),
        "id",
        "protected_metrics",
        errors,
    )
    for index, protected in enumerate(protected_metrics):
        prefix = f"protected_metrics[{index}]"
        for field in ("metric_path", "unit"):
            if not _text(protected.get(field)):
                errors.append(f"{prefix}.{field} must be non-empty")
        if protected.get("aggregation") not in AGGREGATIONS:
            errors.append(
                f"{prefix}.aggregation is invalid: "
                f"{protected.get('aggregation')}"
            )
        if protected.get("mode") not in PROTECTION_MODES:
            errors.append(f"{prefix}.mode is invalid")
        threshold = protected.get("threshold")
        if not _number(threshold) or float(threshold) < 0:
            errors.append(f"{prefix}.threshold must be non-negative")

    requires_independent = contract.get(
        "acceptance_requires_independent_evidence"
    )
    if not isinstance(requires_independent, bool):
        errors.append(
            "acceptance_requires_independent_evidence must be boolean"
        )
    elif requires_independent and not (
        {"independent", "held_out"} & reference_roles
    ):
        warnings.append(
            "Contract requires independent evidence, but no independent or "
            "held_out reference dataset is currently registered"
        )
    if purpose == "predictive_skill":
        if requires_independent is not True:
            errors.append(
                "predictive_skill requires "
                "acceptance_requires_independent_evidence=true"
            )
        if not any(
            objective.get("evidence_role") in {"independent", "held_out"}
            for objective in objectives
        ):
            errors.append(
                "predictive_skill requires at least one independent or "
                "held_out objective"
            )
    if purpose in {"process_diagnosis", "sensitivity_analysis"} and any(
        objective.get("evidence_role") == "model_internal"
        and objective.get("direction") in {"minimize", "maximize"}
        for objective in objectives
    ):
        warnings.append(
            "Directional model-internal objectives can test a response "
            "hypothesis, but cannot by themselves establish better "
            "simulation quality"
        )

    stop_conditions = contract.get("stop_conditions")
    if (
        not isinstance(stop_conditions, list)
        or not stop_conditions
        or any(not _text(item) for item in stop_conditions)
    ):
        errors.append(
            "stop_conditions must contain non-empty strings"
        )

    return {
        "validation_type": "evaluation_contract",
        "schema_version": SCHEMA_VERSION,
        "contract_id": contract.get("contract_id"),
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> None:
    """Validate one evaluation contract from the command line."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--contract", required=True)
    parser.add_argument("--output")
    parser.add_argument("--allow-draft", action="store_true")
    args = parser.parse_args()

    report = validate_contract(
        load_json(args.contract),
        require_frozen=not args.allow_draft,
    )
    if args.output:
        write_json(args.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["valid"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
