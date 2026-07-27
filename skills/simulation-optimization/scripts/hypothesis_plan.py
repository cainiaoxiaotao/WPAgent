"""Create auditable hypothesis-card drafts from diagnostic evidence."""

from __future__ import annotations

import argparse
import json
import uuid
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


def _issue_object(value: Any) -> dict[str, Any]:
    """Normalize one diagnostic issue without inventing evidence."""
    if isinstance(value, str):
        return {"problem": value}
    if isinstance(value, dict):
        return value
    return {"problem": str(value)}


def build_hypothesis_cards(
    contract: dict[str, Any],
    diagnostics: dict[str, Any],
) -> dict[str, Any]:
    """Build low-confidence drafts that require scientific review."""
    issues = diagnostics.get("issues", [])
    if isinstance(issues, (str, dict)):
        issues = [issues]
    if not isinstance(issues, list):
        raise ValueError("diagnostics.issues must be an array")

    protected_ids = [
        item.get("id")
        for item in contract.get("protected_metrics", [])
        if isinstance(item, dict) and item.get("id")
    ]
    cards: list[dict[str, Any]] = []
    for raw_issue in issues:
        issue = _issue_object(raw_issue)
        cards.append(
            {
                "hypothesis_id": f"hypothesis_{uuid.uuid4().hex[:10]}",
                "problem": str(
                    issue.get("problem", "Unspecified diagnostic issue")
                ),
                "evidence_artifact_ids": list(
                    issue.get("evidence_artifact_ids", [])
                ),
                "evidence_summary": str(
                    issue.get(
                        "evidence_summary",
                        "Replace with a factual, quantified evidence summary.",
                    )
                ),
                "physical_mechanism": str(
                    issue.get(
                        "physical_mechanism",
                        "State a physically testable mechanism.",
                    )
                ),
                "alternative_explanations": list(
                    issue.get("alternative_explanations", [])
                ),
                "proposed_changes": list(
                    issue.get("proposed_changes", [])
                ),
                "expected_response": str(
                    issue.get(
                        "expected_response",
                        "Reference contract objective IDs and expected direction.",
                    )
                ),
                "falsification_condition": str(
                    issue.get(
                        "falsification_condition",
                        "State the result that would reject this hypothesis.",
                    )
                ),
                "protected_metric_ids": protected_ids,
                "confidence": str(issue.get("confidence", "low")),
                "estimated_cost": issue.get("estimated_cost", {}),
                "risks": list(issue.get("risks", [])),
                "rerun_skills": list(issue.get("rerun_skills", [])),
                "status": "draft",
            }
        )

    return {
        "schema_version": "1.0",
        "contract_id": contract.get("contract_id"),
        "simulation_case_id": contract.get("simulation_case_id"),
        "hypotheses": cards,
        "review_required": True,
        "instructions": [
            "Delete unsupported cards.",
            "Replace every placeholder before user presentation.",
            "Prefer one independently testable change per Candidate.",
        ],
    }


def main() -> None:
    """Create hypothesis-card drafts."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--contract", required=True)
    parser.add_argument("--diagnostics", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    write_json(
        args.output,
        build_hypothesis_cards(
            load_json(args.contract),
            load_json(args.diagnostics),
        ),
    )


if __name__ == "__main__":
    main()
