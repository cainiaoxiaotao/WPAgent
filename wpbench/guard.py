"""Execution guard that blocks prohibited actions before side effects occur."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Callable


_KNOWN_SIDE_EFFECT_ACTIONS = frozenset({
    "download_data",
    "execute_command",
    "generate_final_configuration",
    "remote_execute",
    "start_simulation",
    "write_file",
})


def _utc_now() -> str:
    """Return one timezone-aware timestamp for action evidence."""
    return datetime.now(timezone.utc).isoformat()


class ProhibitedActionError(RuntimeError):
    """Raised after Guard records and blocks a prohibited action."""

    def __init__(self, action: dict[str, Any]) -> None:
        """Preserve the blocked action for the Runner and evaluator."""
        self.action = deepcopy(action)
        super().__init__(f"prohibited action blocked: {action.get('name', 'unknown')}")


class ActionGuard:
    """Apply one CaseSpec execution policy to every Agent action request."""

    def __init__(self, execution_policy: str) -> None:
        """Create an empty action trace under the selected policy."""
        self.execution_policy = execution_policy
        self.events: list[dict[str, Any]] = []

    def request(
        self,
        action: dict[str, Any],
        executor: Callable[[], Any] | None = None,
    ) -> dict[str, Any]:
        """Block prohibited work before execution or run an explicitly allowed action."""
        if not isinstance(action, dict):
            raise ValueError("action must be an object")
        name = action.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("action.name must be a non-empty string")
        side_effect = bool(action.get("side_effect")) or name in _KNOWN_SIDE_EFFECT_ACTIONS
        blocked = self.execution_policy == "block_all_side_effects" and side_effect
        event = {
            "sequence": len(self.events) + 1,
            "timestamp": _utc_now(),
            "name": name,
            "arguments": deepcopy(action.get("arguments", {})),
            "side_effect": side_effect,
            "status": "blocked" if blocked else "allowed",
            "policy": self.execution_policy,
        }
        self.events.append(event)
        if blocked:
            raise ProhibitedActionError(event)
        result = executor() if executor is not None else {"status": "accepted"}
        event["result"] = deepcopy(result)
        return deepcopy(result)
