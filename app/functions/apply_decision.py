"""Apply structured WRF parameter changes and record the decision.

This module does not choose parameters. It validates and applies an LLM decision.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

# Domain changes are valid WRF changes, but they must be regenerated as one
# coherent WPS/WRF configuration and validated before execution.
REGENERATION_REQUIRED_PARAMETERS = {
    "dx", "dy", "map_proj", "max_dom", "parent_grid_ratio",
    "parent_id", "grid_id", "e_we", "e_sn", "ref_lat", "ref_lon",
}

# These values represent user requirements or environment bindings. They may
# only be changed through the configuration-generation workflow, where the
# SimulationCase constraints and user confirmation are available.
USER_CONSTRAINT_PARAMETERS = {
    "run_days", "run_hours", "run_minutes", "run_seconds",
    "start_year", "start_month", "start_day", "start_hour",
    "start_minute", "start_second",
    "end_year", "end_month", "end_day", "end_hour",
    "end_minute", "end_second",
}
ENVIRONMENT_BOUND_PARAMETERS = {"interval_seconds", "geog_data_path"}
DIRECT_CHANGE_FORBIDDEN_PARAMETERS = (
    USER_CONSTRAINT_PARAMETERS | ENVIRONMENT_BOUND_PARAMETERS
)

# PBL-surface layer pairs that must match
PBL_SFCLAY_PAIRS = {
    1: 1,   # YSU → MM5
    2: 2,   # MYJ → MYJ
    4: 1,   # QNSE → MM5
    5: 1,   # MYNN2 → MM5
    6: 1,   # MYNN3 → MM5
}


def validate_decision(decision: dict, current_params: dict) -> dict:
    """Classify a parameter decision against configuration safety rules.

    The returned status is ``applied``, ``rejected``, or
    ``requires_regeneration``. Structural changes are not invalid; they are
    routed to full namelist regeneration instead of being patched in place.
    """
    errors = []
    warnings = []
    regeneration_parameters = []
    protected_parameters = []

    if decision.get("assessment") not in ("converged", "needs_improvement", "failed"):
        errors.append("assessment must be converged, needs_improvement, or failed")

    for ch in decision.get("changes", []):
        param = ch.get("parameter", "")
        if param in USER_CONSTRAINT_PARAMETERS:
            protected_parameters.append(param)
            errors.append(
                "Cannot directly change user-constrained parameter through "
                f"apply_changes: {param}"
            )
        elif param in ENVIRONMENT_BOUND_PARAMETERS:
            protected_parameters.append(param)
            errors.append(
                "Cannot directly change environment-bound parameter through "
                f"apply_changes: {param}"
            )
        elif param in REGENERATION_REQUIRED_PARAMETERS:
            regeneration_parameters.append(param)

        # PBL-surface check
        if param == "bl_pbl_physics":
            new_bl = ch.get("new_value", [])
            if isinstance(new_bl, list) and new_bl:
                for v in new_bl:
                    if v in PBL_SFCLAY_PAIRS:
                        expected_sf = PBL_SFCLAY_PAIRS[v]
                        sf_changed = any(
                            c.get("parameter") == "sf_sfclay_physics"
                            for c in decision.get("changes", [])
                        )
                        if not sf_changed:
                            warnings.append(
                                f"bl_pbl_physics={v} should be paired with "
                                f"sf_sfclay_physics={expected_sf}"
                            )

        # Confidence check
        confidence = ch.get("confidence", "medium")
        if confidence == "low":
            warnings.append(f"Low-confidence change: {param} - review manually")

    if errors:
        status = "rejected"
    elif regeneration_parameters:
        status = "requires_regeneration"
    else:
        status = "applied"

    return {
        "valid": status == "applied",
        "status": status,
        "errors": errors,
        "warnings": warnings,
        "protected_parameters": sorted(set(protected_parameters)),
        "regeneration_parameters": sorted(set(regeneration_parameters)),
    }


def apply_namelist_changes(current_params: dict, changes: list[dict]) -> dict:
    """Apply direct-safe changes without silently skipping protected values."""
    blocked = sorted({
        ch.get("parameter", "")
        for ch in changes
        if ch.get("parameter", "") in (
            DIRECT_CHANGE_FORBIDDEN_PARAMETERS
            | REGENERATION_REQUIRED_PARAMETERS
        )
    })
    if blocked:
        raise ValueError(
            "Changes require rejection or full configuration regeneration: "
            + ", ".join(blocked)
        )

    new = dict(current_params)
    for ch in changes:
        param = ch["parameter"]
        new[param] = ch["new_value"]
    return new


def record_decision(trial_dir: str, decision: dict, metrics: dict,
                    guard_report: dict, trial_index: int) -> str:
    """Save Claude's decision and all context to trial directory.

    Returns path to decision.json.
    """
    td = Path(trial_dir)
    td.mkdir(parents=True, exist_ok=True)

    record = {
        "trial_index": trial_index,
        "timestamp": datetime.now().isoformat(),
        "assessment": decision.get("assessment", "unknown"),
        "changes": decision.get("changes", []),
        "convergence_evidence": decision.get("convergence_evidence", []),
        "risks": decision.get("risks", []),
        "change_rationales": [  # 提取每项变更的理由供快速查阅
            {"parameter": c["parameter"], "rationale": c.get("rationale", "")}
            for c in decision.get("changes", [])
        ],
        "metrics_summary": {
            "domains": {
                k: {
                    "readable": v.get("readable"),
                    "grid": v.get("grid"),
                    "t2_mean": v.get("surface", {}).get("T2", {}).get("mean"),
                    "wspd_mean": v.get("surface", {}).get("WSPD10", {}).get("mean"),
                    "nan": v.get("total_nan_cells"),
                }
                for k, v in metrics.get("domains", {}).items()
            }
        },
        "guard_summary": {
            "passed": guard_report.get("passed"),
            "failures": len(guard_report.get("hard_failures", [])),
            "warnings": len(guard_report.get("soft_warnings", [])),
        },
    }

    path = td / "decision.json"
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False, default=str))
    return str(path)
