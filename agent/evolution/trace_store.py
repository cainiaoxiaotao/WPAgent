"""Structured execution traces for agent runs."""

from __future__ import annotations

import threading
import uuid
import re
from pathlib import Path
from typing import Any

from agent.evolution.utils import atomic_write_json, read_json, redact, stable_hash, utc_now

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_TRACE_ROOT = ROOT / "data" / "traces"


def _safe_segment(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value or "").strip("._")
    return cleaned[:100] or fallback


class TraceRecorder:
    """Incrementally persists one run so crashes still leave usable evidence."""

    def __init__(
        self,
        project_id: str,
        user_input: str,
        model: str,
        provider: str,
        system_prompt: str,
        tool_schemas: list[dict],
        trace_root: Path | None = None,
    ):
        self.project_id = _safe_segment(project_id, "default")
        self.run_id = f"{utc_now()[:10].replace('-', '')}_{uuid.uuid4().hex[:12]}"
        self.run_dir = (trace_root or DEFAULT_TRACE_ROOT) / self.project_id / self.run_id
        self.path = self.run_dir / "trace.json"
        self._lock = threading.Lock()
        self._data = {
            "schema_version": 1,
            "run_id": self.run_id,
            "project_id": self.project_id,
            "status": "running",
            "started_at": utc_now(),
            "finished_at": None,
            "user_input": user_input,
            "model": model,
            "provider": provider,
            "harness": {
                "system_prompt_hash": stable_hash(system_prompt),
                "tool_schema_hash": stable_hash(tool_schemas),
                "tool_count": len(tool_schemas),
            },
            "events": [],
            "tool_calls": [],
            "artifacts": [],
            "final_response": "",
            "error": None,
            "metrics": {},
        }
        self._flush()

    def _flush(self) -> None:
        atomic_write_json(self.path, self._data)

    def event(self, event_type: str, data: Any = None) -> None:
        with self._lock:
            self._data["events"].append({
                "timestamp": utc_now(),
                "type": event_type,
                "data": redact(data or {}),
            })
            self._flush()

    def tool_start(self, tool_call_id: str, name: str, tool_input: dict) -> None:
        with self._lock:
            self._data["tool_calls"].append({
                "tool_call_id": tool_call_id,
                "name": name,
                "input": redact(tool_input),
                "started_at": utc_now(),
                "finished_at": None,
                "status": "running",
                "output": None,
            })
            self._flush()

    def tool_end(self, tool_call_id: str, status: str, output: Any) -> None:
        with self._lock:
            call = next(
                (item for item in reversed(self._data["tool_calls"])
                 if item["tool_call_id"] == tool_call_id),
                None,
            )
            if call is None:
                call = {
                    "tool_call_id": tool_call_id,
                    "name": "unknown",
                    "input": {},
                    "started_at": None,
                }
                self._data["tool_calls"].append(call)
            call.update({
                "finished_at": utc_now(),
                "status": status,
                "output": redact(output),
            })
            self._extract_artifacts(call)
            self._flush()

    def _extract_artifacts(self, call: dict) -> None:
        output = call.get("output")
        if not isinstance(output, dict):
            return
        for key in ("config_dir", "trial_dir", "trial_archive", "provenance_path", "file", "path"):
            value = output.get(key)
            if value:
                artifact = {"type": key, "path": str(value), "tool": call.get("name")}
                if artifact not in self._data["artifacts"]:
                    self._data["artifacts"].append(artifact)

        if call.get("name") in {"check_guard", "check_requirement", "validate_output"}:
            self._data["metrics"][call["name"]] = output

    def finalize(self, status: str, final_response: str = "", error: str | None = None) -> None:
        with self._lock:
            self._data.update({
                "status": status,
                "finished_at": utc_now(),
                "final_response": final_response,
                "error": error,
            })
            self._flush()

    @property
    def data(self) -> dict:
        return dict(self._data)


class TraceStore:
    def __init__(self, root: Path | None = None):
        self.root = root or DEFAULT_TRACE_ROOT

    def list_traces(self, project_id: str = "", limit: int = 100) -> list[dict]:
        base = self.root / project_id if project_id else self.root
        if not base.exists():
            return []
        traces = []
        for path in base.rglob("trace.json"):
            data = read_json(path, {})
            if data:
                traces.append({
                    "run_id": data.get("run_id"),
                    "project_id": data.get("project_id"),
                    "status": data.get("status"),
                    "started_at": data.get("started_at"),
                    "finished_at": data.get("finished_at"),
                    "user_input": data.get("user_input", "")[:200],
                    "tool_call_count": len(data.get("tool_calls", [])),
                    "path": str(path),
                })
        traces.sort(key=lambda item: item.get("started_at") or "", reverse=True)
        return traces[:max(1, limit)]

    def get_trace(self, project_id: str, run_id: str) -> dict | None:
        path = self.root / project_id / run_id / "trace.json"
        return read_json(path, None)
