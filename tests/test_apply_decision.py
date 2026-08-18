from __future__ import annotations

import json

import pytest

from agent.tools.wrf.tools import _handle_apply_changes
from app.functions.apply_decision import (
    apply_namelist_changes,
    validate_decision,
)


def _decision(*changes: dict) -> dict:
    """Build the structured decision consumed by the validation function."""
    return {"assessment": "needs_improvement", "changes": list(changes)}


def _call_apply_changes(current_params: dict, changes: list[dict]) -> dict:
    """Invoke the callable registered behind Agno's Function wrapper."""
    return json.loads(_handle_apply_changes.entrypoint(
        current_params_json=json.dumps(current_params),
        changes_json=json.dumps(changes),
    ))


def test_direct_physics_change_can_be_applied() -> None:
    decision = _decision({"parameter": "mp_physics", "new_value": 8})

    validation = validate_decision(decision, {"mp_physics": 6})
    updated = apply_namelist_changes(
        {"mp_physics": 6}, decision["changes"]
    )

    assert validation["status"] == "applied"
    assert validation["valid"] is True
    assert updated == {"mp_physics": 8}


def test_domain_change_requires_full_regeneration() -> None:
    result = _call_apply_changes(
        {"dx": [27000, 9000, 3000, 1000]},
        [
            {"parameter": "dx", "new_value": [27000, 9000, 3000, 500]}
        ],
    )

    assert result["status"] == "requires_regeneration"
    assert result["affected_parameters"] == ["dx"]
    assert result["next_action"]["skill"] == "wrf-namelist-generation"
    assert "new_params" not in result


def test_user_time_constraint_is_rejected_for_direct_change() -> None:
    result = _call_apply_changes(
        {"start_hour": 0},
        [
            {"parameter": "start_hour", "new_value": 6}
        ],
    )

    assert result["status"] == "rejected"
    assert result["affected_parameters"] == ["start_hour"]
    assert "user-constrained" in result["errors"][0]


def test_mixed_direct_and_structural_changes_are_atomic() -> None:
    result = _call_apply_changes(
        {"dx": [9000, 3000], "mp_physics": 6},
        [
            {"parameter": "mp_physics", "new_value": 8},
            {"parameter": "dx", "new_value": [9000, 1000]},
        ],
    )

    assert result["status"] == "requires_regeneration"
    assert result["affected_parameters"] == ["dx"]
    assert "new_params" not in result


def test_low_level_apply_refuses_to_silently_skip_structural_change() -> None:
    with pytest.raises(ValueError, match="full configuration regeneration"):
        apply_namelist_changes(
            {"dx": [9000, 3000]},
            [{"parameter": "dx", "new_value": [9000, 1000]}],
        )
