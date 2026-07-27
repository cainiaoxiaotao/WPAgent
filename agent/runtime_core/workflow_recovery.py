"""Runtime helpers for moving a failed business step into recovery."""

from __future__ import annotations

import json
from typing import Any

from agent.records.simulation_records import update_workflow_step_status
from agent.runtime_core.lifecycle_context import RuntimeLifecycleState


_ERROR_STATUSES = frozenset({"failed", "error", "rejected"})
_MAX_REASON_LENGTH = 500


def _tool_error_reason(tool_name: str, result_str: str) -> str | None:
    """Extract a short, human-readable failure reason from one tool result."""
    try:
        payload = json.loads(result_str)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None

    status = str(payload.get("status") or "").lower()
    is_error = status in _ERROR_STATUSES or payload.get("valid") is False
    if not is_error:
        return None

    detail: Any = payload.get("error") or payload.get("message") or payload.get("errors")
    if isinstance(detail, list):
        detail = "; ".join(str(item) for item in detail[:3])
    if not isinstance(detail, str) or not detail.strip():
        detail = f"工具返回 status={payload.get('status', 'error')}"
    prefix = "工具"
    if payload.get("retryable") is False:
        prefix = "工具不可原样重试"
    return f"{prefix} {tool_name} 失败: {detail.strip()[:_MAX_REASON_LENGTH]}"


def block_active_workflow_step_for_tool_error(
    lifecycle_state: RuntimeLifecycleState,
    *,
    tool_name: str,
    result_str: str,
) -> str | None:
    """Block a step only when the owning business tool explicitly requests it.

    Read-only and diagnostic tools may fail while the underlying simulation remains
    healthy. Requiring an explicit flag prevents an observation failure from
    mutating business lifecycle state.
    """
    if tool_name == "update_workflow_step_status":
        return None
    if not (
        lifecycle_state.project_id
        and lifecycle_state.conversation_id
        and lifecycle_state.simulation_case_id
        and lifecycle_state.workflow_step_id
    ):
        return None

    try:
        payload = json.loads(result_str)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(payload, dict) or payload.get("affects_workflow") is not True:
        return None

    reason = _tool_error_reason(tool_name, result_str)
    if reason is None:
        return None

    try:
        step = update_workflow_step_status(
            lifecycle_state.project_id,
            lifecycle_state.conversation_id,
            lifecycle_state.simulation_case_id,
            lifecycle_state.workflow_step_id,
            "blocked",
            status_reason=reason,
        )
    except ValueError:
        # A terminal step cannot be blocked again. Keep the original record intact.
        return None
    return reason if step is not None else None
