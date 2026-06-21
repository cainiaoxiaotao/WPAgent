"""Parameter provenance records."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent.evolution.utils import atomic_write_json, utc_now

CONFIDENCE = {
    "user": 1.0,
    "scenario": 0.95,
    "skill": 0.9,
    "experience": 0.7,
    "knowledge": 0.65,
    "derived": 0.95,
    "automatic_fix": 0.85,
    "default": 0.5,
    "llm_inference": 0.4,
}


class ParameterProvenance:
    def __init__(self):
        self._records: dict[str, dict] = {}

    def set(
        self,
        name: str,
        value: Any,
        source_type: str,
        source_id: str = "",
        reason: str = "",
        evidence: list[str] | None = None,
        confidence: float | None = None,
    ) -> None:
        self._records[name] = {
            "value": value,
            "source_type": source_type,
            "source_id": source_id,
            "reason": reason,
            "evidence": evidence or [],
            "confidence": confidence if confidence is not None else CONFIDENCE.get(source_type, 0.4),
        }

    def seed_user(self, params: dict) -> None:
        for key, value in params.items():
            self.set(key, value, "user", reason="用户或调用方明确提供")

    def fill_missing(
        self,
        params: dict,
        values: dict,
        source_type: str,
        source_id: str,
        reason: str,
        evidence: list[str] | None = None,
    ) -> list[str]:
        filled = []
        for key, value in values.items():
            if key in params:
                continue
            params[key] = value
            self.set(key, value, source_type, source_id, reason, evidence)
            filled.append(key)
        return filled

    def ensure_defaults(self, values: dict) -> None:
        for key, value in values.items():
            if key not in self._records:
                self.set(key, value, "default", reason="代码内置回退值")

    def update_value(self, name: str, value: Any) -> None:
        if name in self._records:
            self._records[name]["value"] = value

    def to_dict(self) -> dict:
        return {
            "schema_version": 1,
            "generated_at": utc_now(),
            "parameters": self._records,
        }

    def write(self, path: Path) -> str:
        atomic_write_json(path, self.to_dict())
        return str(path)
