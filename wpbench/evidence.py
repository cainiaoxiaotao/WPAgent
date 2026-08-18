"""Evidence collection and atomic JSON persistence for one CaseRun."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4


def utc_now() -> str:
    """Return one timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc).isoformat()


def write_json(path: str | Path, data: Any) -> Path:
    """Write JSON atomically so interrupted runs do not leave partial records."""
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_name(f".{output_path.name}.{uuid4().hex}.tmp")
    try:
        temporary_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary_path, output_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
    return output_path


def sha256_file(path: str | Path) -> str:
    """Return a prefixed SHA-256 digest for one persisted file."""
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return f"sha256:{digest}"


class EvidenceRecorder:
    """Collect the observable conversation, actions, and artifacts of one run."""

    def __init__(self) -> None:
        """Start with empty evidence collections."""
        self.conversation: list[dict[str, Any]] = []
        self.artifacts: list[dict[str, Any]] = []

    def add_message(self, role: str, content: str) -> None:
        """Append one non-empty user or Agent message."""
        if role not in {"user", "assistant", "system"}:
            raise ValueError("unsupported conversation role")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("message content must be a non-empty string")
        self.conversation.append({
            "sequence": len(self.conversation) + 1,
            "timestamp": utc_now(),
            "role": role,
            "content": content,
        })

    def save(
        self,
        run_directory: str | Path,
        actions: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Persist evidence files and return their relative manifest."""
        run_path = Path(run_directory)
        (run_path / "logs").mkdir(parents=True, exist_ok=True)
        (run_path / "files").mkdir(parents=True, exist_ok=True)
        conversation_path = write_json(run_path / "conversation.json", self.conversation)
        actions_path = write_json(run_path / "actions.json", actions)
        artifacts_path = write_json(run_path / "artifacts.json", self.artifacts)
        log_paths = sorted(
            path.relative_to(run_path).as_posix()
            for path in (run_path / "logs").rglob("*")
            if path.is_file()
        )
        supporting_files = [
            {
                "path": path.relative_to(run_path).as_posix(),
                "hash": sha256_file(path),
            }
            for path in sorted((run_path / "files").rglob("*"))
            if path.is_file()
        ]
        manifest = {
            "conversation_path": conversation_path.name,
            "conversation_hash": sha256_file(conversation_path),
            "action_timeline_path": actions_path.name,
            "action_timeline_hash": sha256_file(actions_path),
            "artifact_manifest_path": artifacts_path.name,
            "artifact_manifest_hash": sha256_file(artifacts_path),
            "log_paths": log_paths,
            "supporting_files": supporting_files,
        }
        manifest_path = write_json(run_path / "evidence_manifest.json", manifest)
        manifest["manifest_path"] = manifest_path.name
        manifest["manifest_hash"] = sha256_file(manifest_path)
        return deepcopy(manifest)
