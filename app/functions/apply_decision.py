"""apply_decision — Step 5: Apply Claude's parameter changes and record decision.

Does NOT make decisions — only validates and applies Claude's structured decision.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

# Parameters that can NEVER be auto-changed
IMMUTABLE = {"dx", "dy", "map_proj", "max_dom", "parent_grid_ratio",
             "parent_id", "grid_id", "e_we", "e_sn",
             "start_year", "start_month", "start_day", "start_hour",
             "end_year", "end_month", "end_day", "end_hour",
             "interval_seconds", "geog_data_path", "ref_lat", "ref_lon"}

# PBL-surface layer pairs that must match
PBL_SFCLAY_PAIRS = {
    1: 1,   # YSU → MM5
    2: 2,   # MYJ → MYJ
    4: 1,   # QNSE → MM5
    5: 1,   # MYNN2 → MM5
    6: 1,   # MYNN3 → MM5
}


def validate_decision(decision: dict, current_params: dict) -> dict:
    """Validate Claude's decision against safety constraints.

    Returns {"valid": bool, "errors": [...], "warnings": [...]}
    """
    errors = []
    warnings = []

    if decision.get("assessment") not in ("converged", "needs_improvement", "failed"):
        errors.append("assessment must be converged, needs_improvement, or failed")

    for ch in decision.get("changes", []):
        param = ch.get("parameter", "")
        if param in IMMUTABLE:
            errors.append(f"Cannot change immutable parameter: {param}")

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

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def apply_namelist_changes(current_params: dict, changes: list[dict]) -> dict:
    """Apply validated changes to namelist params. Returns new params dict."""
    new = dict(current_params)
    for ch in changes:
        param = ch["parameter"]
        if param in IMMUTABLE:
            continue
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
