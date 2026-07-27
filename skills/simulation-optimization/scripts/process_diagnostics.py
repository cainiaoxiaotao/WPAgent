"""Template for process-oriented WRF/PALM optimization diagnostics.

Copy this file into the active SimulationCase work directory before editing it.
The skill copy is a reusable template; the case copy is the reproducible run
artifact.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def load_json(path: str | Path) -> dict[str, Any]:
    """Load a JSON object from disk."""
    with Path(path).open("r", encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return data


def write_json(path: str | Path, data: dict[str, Any]) -> None:
    """Write a JSON object with stable formatting."""
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def build_process_chain(contract: dict[str, Any]) -> list[dict[str, Any]]:
    """Create process-chain diagnostics from the evaluation contract."""
    target_model = contract.get("target_model", "unknown")
    focus = contract.get("research_focus", [])
    if isinstance(focus, str):
        focus = [focus]

    chains: list[dict[str, Any]] = []
    if target_model.lower() == "wrf":
        chains.append(
            {
                "name": "boundary_layer_chain",
                "question": "Do surface fluxes, PBL growth, and near-surface fields respond consistently?",
                "variables": ["SWDOWN", "HFX", "LH", "PBLH", "T2", "U10", "V10"],
                "notes": "Adapt variable names to available wrfout files before running.",
            }
        )
    research_goal = str(contract.get("research_goal", "")).lower()
    has_assimilated_data = any(
        isinstance(item, dict) and item.get("role") == "assimilated"
        for item in contract.get("reference_datasets", [])
    )
    if (
        "radar_fdda" in focus
        or "fdda" in focus
        or "nudging" in research_goal
        or has_assimilated_data
    ):
        chains.append(
            {
                "name": "radar_fdda_response",
                "question": "Does nudging improve the target-height wind field during the assimilation window?",
                "variables": ["U", "V", "WSPD", "WDIR"],
                "data_role": "assimilated",
                "evidence_name": "assimilation_fit",
                "height_reference_checks": [
                    "Read station_altitude and height_reference from radar_metadata.json.",
                    "Use height_agl = height_msl - station_altitude when AGL is required.",
                    "Read OBS_DOMAIN wind fields as U and V components, not WDIR and WSPD.",
                ],
                "notes": (
                    "Match radar height, time, and representativeness before "
                    "computing error. Assimilated observations do not provide "
                    "independent predictive-skill evidence."
                ),
            }
        )
    if target_model.lower() == "palm":
        chains.append(
            {
                "name": "palm_microclimate_chain",
                "question": "Are inflow, spin-up, near-surface winds, and heat signals physically consistent?",
                "variables": ["u", "v", "w", "theta", "ustar", "shf"],
                "notes": "Adapt names to PALM output conventions for this case.",
            }
        )
    if not chains:
        chains.append(
            {
                "name": "generic_process_chain",
                "question": (
                    "Which process variables connect the configured forcing "
                    "to the declared research objective?"
                ),
                "variables": [],
                "notes": (
                    "Populate from the evaluation contract and model "
                    "metadata before running diagnostics."
                ),
            }
        )
    return chains


def main() -> None:
    """Generate a process-diagnostic plan from an evaluation contract."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--contract", required=True, help="Path to scenario_evaluation JSON.")
    parser.add_argument("--output", required=True, help="Path to write diagnostic JSON.")
    args = parser.parse_args()

    contract = load_json(args.contract)
    result = {
        "schema_version": "1.0",
        "diagnostic_type": "process_diagnostics",
        "contract_id": contract.get("contract_id"),
        "simulation_case_id": contract.get("simulation_case_id"),
        "source_contract": str(args.contract),
        "process_chains": build_process_chain(contract),
        "required_edits_before_use": [
            "Bind real file paths.",
            "Confirm variable names and units.",
            "Add scale matching and plotting code for the active case.",
        ],
    }
    write_json(args.output, result)


if __name__ == "__main__":
    main()
