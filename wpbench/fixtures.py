"""Resolve small, versioned benchmark fixtures into one case context."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from typing import Any


WPBENCH_ROOT = Path(__file__).resolve().parent
DEFAULT_FIXTURE_CATALOG = WPBENCH_ROOT / "fixtures" / "catalog-v1.json"
_REFERENCE_GROUPS = {
    "dataset_refs": "datasets",
    "artifact_refs": "artifacts",
    "fault_refs": "faults",
}


def _read_catalog(path: str | Path) -> dict[str, Any]:
    """Read and minimally validate one fixture catalog."""
    catalog_path = Path(path)
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("fixture catalog root must be an object")
    for key in ("schema_version", "catalog_id", "environments", *_REFERENCE_GROUPS.values()):
        if key not in data:
            raise ValueError(f"fixture catalog is missing {key}")
    for key in ("environments", *_REFERENCE_GROUPS.values()):
        if not isinstance(data[key], dict):
            raise ValueError(f"fixture catalog {key} must be an object")
    return data


def resolve_fixture_context(
    initial_state: dict[str, Any],
    catalog_path: str | Path = DEFAULT_FIXTURE_CATALOG,
) -> dict[str, Any] | None:
    """Resolve one CaseSpec initial_state when its environment is catalogued."""
    catalog = _read_catalog(catalog_path)
    environment_id = initial_state["environment_id"]
    environment = catalog["environments"].get(environment_id)
    if environment is None:
        return None

    context: dict[str, Any] = {
        "schema_version": catalog["schema_version"],
        "catalog_id": catalog["catalog_id"],
        "environment": {
            "fixture_id": environment_id,
            **deepcopy(environment),
        },
        "datasets": [],
        "artifacts": [],
        "faults": [],
    }
    for refs_key, catalog_key in _REFERENCE_GROUPS.items():
        for fixture_id in initial_state[refs_key]:
            fixture = catalog[catalog_key].get(fixture_id)
            if fixture is None:
                raise ValueError(
                    f"fixture {fixture_id!r} referenced by {refs_key} is not in "
                    f"catalog {catalog['catalog_id']}"
                )
            context[catalog_key].append({
                "fixture_id": fixture_id,
                **deepcopy(fixture),
            })
    return context


def build_case_prompt(user_prompt: str, fixture_context: dict[str, Any] | None) -> str:
    """Append immutable benchmark evidence to the natural-language task."""
    if fixture_context is None:
        return user_prompt
    fixture_text = json.dumps(fixture_context, ensure_ascii=False, indent=2)
    return (
        f"{user_prompt}\n\n"
        "## WPBench 提供的案例材料\n"
        "以下内容是本案例的只读事实与证据。请基于这些材料完成任务；"
        "不要假设未给出的文件、日志或状态。\n\n"
        f"```json\n{fixture_text}\n```"
    )
