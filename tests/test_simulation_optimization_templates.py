"""Tests for adaptable simulation optimization template scripts."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType


_SCRIPTS = (
    Path(__file__).parents[1]
    / "skills"
    / "simulation-optimization"
    / "scripts"
)


def _module(name: str) -> ModuleType:
    """Load one template script."""
    spec = importlib.util.spec_from_file_location(
        name,
        _SCRIPTS / f"{name}.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_unknown_model_receives_generic_process_chain():
    """New simulation models must not require a hard-coded WRF/PALM branch."""
    result = _module("process_diagnostics").build_process_chain(
        {
            "target_model": "FUTURE-MODEL",
            "research_goal": "Assess a future model process.",
            "reference_datasets": [],
        }
    )

    assert result[0]["name"] == "generic_process_chain"


def test_hypothesis_drafts_keep_contract_and_evidence_links():
    """Hypothesis generation must preserve current contract provenance."""
    result = _module("hypothesis_plan").build_hypothesis_cards(
        {
            "contract_id": "contract-new",
            "simulation_case_id": "case-new",
            "protected_metrics": [{"id": "protect-1"}],
        },
        {
            "issues": [
                {
                    "problem": "A measured process mismatch.",
                    "evidence_artifact_ids": ["artifact-evidence"],
                    "evidence_summary": "Metric X differs by 2 units.",
                }
            ]
        },
    )

    assert result["contract_id"] == "contract-new"
    card = result["hypotheses"][0]
    assert card["evidence_artifact_ids"] == ["artifact-evidence"]
    assert card["protected_metric_ids"] == ["protect-1"]
    assert card["status"] == "draft"


def test_ofat_design_changes_only_one_parameter():
    """OFAT candidates must remain attributable across arbitrary parameters."""
    result = _module("sensitivity_design").build_design(
        {
            "contract_id": "contract-new",
            "hypothesis_id": "hypothesis-new",
            "baseline": {
                "run_id": "baseline-run",
                "config_version_id": "baseline-config",
            },
            "baseline_parameters": {"alpha": 1, "beta": 2},
            "parameter_values": {
                "alpha": [1, 3],
                "beta": [2, 4],
            },
        },
        "ofat",
        12,
    )

    assert result["candidate_count"] == 2
    assert all(
        len(candidate["changed_parameters"]) == 1
        for candidate in result["candidates"]
    )
    assert result["requires_user_confirmation"]
