"""Create a bounded Candidate design without running a simulation."""

from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path
from typing import Any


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


def ofat_design(
    parameters: dict[str, list[Any]],
    baseline: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build one-factor-at-a-time Candidate definitions."""
    candidates: list[dict[str, Any]] = []
    for name, values in parameters.items():
        for value in values:
            if baseline.get(name) == value:
                continue
            candidate = dict(baseline)
            candidate[name] = value
            candidates.append(
                {
                    "candidate_label": f"{name}={value}",
                    "changed_parameters": {
                        name: {
                            "from": baseline.get(name),
                            "to": value,
                        }
                    },
                    "parameters": candidate,
                }
            )
    return candidates


def grid_design(
    parameters: dict[str, list[Any]],
    baseline: dict[str, Any],
    limit: int,
) -> list[dict[str, Any]]:
    """Build a bounded grid while recording every changed parameter."""
    names = list(parameters)
    combinations = itertools.product(
        *(parameters[name] for name in names)
    )
    candidates: list[dict[str, Any]] = []
    for combo in combinations:
        values = dict(zip(names, combo, strict=True))
        if all(baseline.get(name) == value for name, value in values.items()):
            continue
        changed = {
            name: {"from": baseline.get(name), "to": value}
            for name, value in values.items()
            if baseline.get(name) != value
        }
        candidates.append(
            {
                "candidate_label": f"grid-{len(candidates) + 1}",
                "changed_parameters": changed,
                "parameters": {**baseline, **values},
            }
        )
        if len(candidates) >= limit:
            break
    return candidates


def build_design(
    space: dict[str, Any],
    method: str,
    limit: int,
) -> dict[str, Any]:
    """Build a traceable design linked to contract and hypothesis IDs."""
    baseline = space.get("baseline_parameters")
    parameter_values = space.get("parameter_values")
    if not isinstance(baseline, dict):
        raise ValueError("baseline_parameters must be an object")
    if not isinstance(parameter_values, dict) or not parameter_values:
        raise ValueError("parameter_values must be a non-empty object")
    if any(
        not isinstance(values, list) or not values
        for values in parameter_values.values()
    ):
        raise ValueError(
            "Every parameter_values entry must be a non-empty array"
        )
    if method == "ofat":
        candidates = ofat_design(parameter_values, baseline)
    else:
        candidates = grid_design(
            parameter_values,
            baseline,
            limit,
        )
    return {
        "schema_version": "1.0",
        "design_type": "optimization_experiment_design",
        "contract_id": space.get("contract_id"),
        "hypothesis_id": space.get("hypothesis_id"),
        "baseline": space.get("baseline", {}),
        "method": method,
        "candidate_count": len(candidates),
        "candidates": candidates,
        "requires_user_confirmation": True,
        "notes": [
            "This file is a design, not a confirmed experiment plan.",
            "Confirm physical bounds and cost before creating WorkflowSteps.",
        ],
    }


def main() -> None:
    """Generate a bounded OFAT or grid design."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--space", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument(
        "--method",
        choices=["ofat", "limited_grid"],
        default="ofat",
    )
    parser.add_argument("--limit", type=int, default=12)
    args = parser.parse_args()

    if args.limit < 1:
        raise ValueError("--limit must be positive")
    write_json(
        args.output,
        build_design(
            load_json(args.space),
            args.method,
            args.limit,
        ),
    )


if __name__ == "__main__":
    main()
