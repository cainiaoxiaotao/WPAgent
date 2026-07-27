"""Human-readable log helpers for lifecycle and artifact events."""

from __future__ import annotations

import json
from typing import Any

from agent.output import info


def _value(value: Any) -> str:
    """Render one log value without escaping Chinese text."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def log_lifecycle_created(
    entity: str,
    entity_id: str,
    status: str,
    **context: Any,
) -> None:
    """Record creation of one lifecycle entity after persistence succeeds."""
    parts = [
        f"entity={entity}",
        f"id={entity_id}",
        "action=created",
        f"status={status}",
    ]
    parts.extend(f"{key}={_value(value)}" for key, value in context.items() if value)
    info(f"[LIFECYCLE] {' '.join(parts)}")


def log_lifecycle_transition(
    entity: str,
    entity_id: str,
    previous_status: str,
    current_status: str,
) -> None:
    """Record a real lifecycle status transition and ignore unchanged status."""
    if previous_status == current_status:
        return
    info(
        f"[LIFECYCLE] entity={entity} id={entity_id} "
        f"from={previous_status} to={current_status}"
    )


def log_lifecycle_deleted(
    entity: str,
    entity_id: str,
    **context: Any,
) -> None:
    """Record deletion of one lifecycle entity after persistence is removed."""
    parts = [
        f"entity={entity}",
        f"id={entity_id}",
        "action=deleted",
    ]
    parts.extend(f"{key}={_value(value)}" for key, value in context.items() if value)
    info(f"[LIFECYCLE] {' '.join(parts)}")


def log_artifact_event(
    action: str,
    artifact_id: str,
    artifact_type: str,
    status: str,
    *,
    location: str = "",
    previous_status: str = "",
) -> None:
    """Record registration, update, or verification of one Artifact."""
    parts = [
        f"action={action}",
        f"id={artifact_id}",
        f"type={artifact_type or 'unspecified'}",
        f"status={status}",
    ]
    if previous_status and previous_status != status:
        parts.extend([f"from={previous_status}", f"to={status}"])
    if location:
        parts.append(f"location={_value(location)}")
    info(f"[ARTIFACT] {' '.join(parts)}")
