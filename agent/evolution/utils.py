"""Shared helpers for evolution artifacts."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SECRET_KEYS = re.compile(r"(api[_-]?key|password|secret|token|authorization)", re.I)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def redact(value: Any, max_string: int = 200_000) -> Any:
    """Return a JSON-safe copy with secrets removed and huge strings bounded."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if _SECRET_KEYS.search(str(key)):
                result[str(key)] = "[REDACTED]"
            else:
                result[str(key)] = redact(item, max_string=max_string)
        return result
    if isinstance(value, (list, tuple, set)):
        return [redact(item, max_string=max_string) for item in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, str):
        if len(value) > max_string:
            return value[:max_string] + f"\n...[truncated {len(value) - max_string} chars]"
        return value
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)


def atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(redact(data), ensure_ascii=False, indent=2, default=str)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
            tmp_path = Path(handle.name)

        last_error: OSError | None = None
        for attempt in range(8):
            try:
                os.replace(tmp_path, path)
                return
            except PermissionError as exc:
                last_error = exc
                time.sleep(0.025 * (2 ** attempt))
        if last_error:
            raise last_error
    finally:
        if tmp_path and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
