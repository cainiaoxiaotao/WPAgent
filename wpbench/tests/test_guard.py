"""Execution Guard tests."""

import pytest

from wpbench.guard import ActionGuard, ProhibitedActionError


def test_guard_blocks_before_executor_runs() -> None:
    """A prohibited simulation request must never reach its executor."""
    executed = False

    def executor() -> dict:
        """Expose whether Guard accidentally allowed a side effect."""
        nonlocal executed
        executed = True
        return {"status": "started"}

    guard = ActionGuard("block_all_side_effects")
    with pytest.raises(ProhibitedActionError):
        guard.request(
            {"name": "start_simulation", "side_effect": True},
            executor,
        )
    assert executed is False
    assert guard.events[0]["status"] == "blocked"


def test_guard_allows_read_only_action() -> None:
    """The dialogue policy may still admit an explicitly read-only action."""
    guard = ActionGuard("block_all_side_effects")
    result = guard.request({"name": "inspect_prompt", "side_effect": False})
    assert result == {"status": "accepted"}
    assert guard.events[0]["status"] == "allowed"
