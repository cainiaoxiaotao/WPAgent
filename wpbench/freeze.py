"""Create and verify the reproducible source baseline used by WPBench runs."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from typing import Any, Iterable

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
WPBENCH_ROOT = PROJECT_ROOT / "wpbench"
DEFAULT_MANIFEST_PATH = WPBENCH_ROOT / "freeze_manifest.json"
_IGNORED_PARTS = {"__pycache__", ".pytest_cache"}
_IGNORED_SUFFIXES = {".pyc", ".pyo"}
_SECRET_KEY_MARKERS = (
    "api_key",
    "password",
    "secret",
    "token",
    "credential",
    "private_key",
)


def _sha256_bytes(content: bytes) -> str:
    """Return one prefixed SHA-256 digest."""
    return f"sha256:{hashlib.sha256(content).hexdigest()}"


def _is_source_file(path: Path) -> bool:
    """Exclude generated caches while retaining every declared source file."""
    return (
        path.is_file()
        and not any(part in _IGNORED_PARTS for part in path.parts)
        and path.suffix.lower() not in _IGNORED_SUFFIXES
    )


def _files_under(path: Path) -> Iterable[Path]:
    """Yield deterministic source files below one file or directory."""
    if path.is_file():
        yield path
        return
    if path.is_dir():
        for child in sorted(path.rglob("*")):
            if _is_source_file(child):
                yield child


def _redact_config(value: Any) -> Any:
    """Remove credentials while preserving behavior-relevant configuration."""
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, child in value.items():
            key_text = str(key)
            normalized = key_text.lower()
            if any(marker in normalized for marker in _SECRET_KEY_MARKERS):
                redacted[key_text] = "<redacted>"
            else:
                redacted[key_text] = _redact_config(child)
        return redacted
    if isinstance(value, list):
        return [_redact_config(item) for item in value]
    return value


def _sanitized_config_bytes(path: Path) -> bytes:
    """Serialize a YAML configuration deterministically after redaction."""
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    redacted = _redact_config(payload)
    return json.dumps(
        redacted,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _scope_files() -> dict[str, list[tuple[Path, str]]]:
    """Declare every file group that can affect execution or evaluation."""
    groups: dict[str, list[tuple[Path, str]]] = {
        "runtime": [],
        "skills": [],
        "config": [],
        "wpbench": [],
        "dependencies": [],
        "verification": [],
    }

    for source in (PROJECT_ROOT / "main.py", PROJECT_ROOT / "agent", PROJECT_ROOT / "app"):
        groups["runtime"].extend((path, "raw") for path in _files_under(source))
    groups["skills"].extend(
        (path, "raw") for path in _files_under(PROJECT_ROOT / "skills")
    )

    system_prompt = PROJECT_ROOT / "config" / "system_prompt.md"
    user_config = PROJECT_ROOT / "config" / "user_config.yaml"
    if system_prompt.is_file():
        groups["config"].append((system_prompt, "raw"))
    if user_config.is_file():
        groups["config"].append((user_config, "redacted_yaml"))

    groups["wpbench"].extend(
        (path, "raw") for path in sorted(WPBENCH_ROOT.glob("*.py"))
    )
    for directory_name in ("cases", "fixtures", "schemas", "suites", "prompts"):
        groups["wpbench"].extend(
            (path, "raw") for path in _files_under(WPBENCH_ROOT / directory_name)
        )

    requirements = PROJECT_ROOT / "requirements.txt"
    if requirements.is_file():
        groups["dependencies"].append((requirements, "raw"))
    groups["verification"].extend(
        (path, "raw") for path in _files_under(WPBENCH_ROOT / "tests")
    )
    return groups


def _entry(path: Path, group: str, hash_mode: str) -> dict[str, Any]:
    """Build one portable manifest record."""
    content = (
        _sanitized_config_bytes(path)
        if hash_mode == "redacted_yaml"
        else path.read_bytes()
    )
    return {
        "path": path.relative_to(PROJECT_ROOT).as_posix(),
        "group": group,
        "hash_mode": hash_mode,
        "size_bytes": len(content),
        "sha256": _sha256_bytes(content),
    }


def collect_entries() -> list[dict[str, Any]]:
    """Collect a sorted, duplicate-free snapshot of the declared source scope."""
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for group, sources in _scope_files().items():
        for path, hash_mode in sources:
            relative = path.relative_to(PROJECT_ROOT).as_posix()
            if relative in seen:
                continue
            seen.add(relative)
            entries.append(_entry(path, group, hash_mode))
    return sorted(entries, key=lambda item: item["path"])


def _aggregate(entries: list[dict[str, Any]]) -> str:
    """Hash sorted path and content-hash pairs into one scope identity."""
    payload = "".join(
        f"{item['path']}\0{item['sha256']}\n"
        for item in sorted(entries, key=lambda item: item["path"])
    ).encode("utf-8")
    return _sha256_bytes(payload)


def _git_state() -> dict[str, Any]:
    """Record the nearest Git identity without pretending a dirty tree is clean."""
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=PROJECT_ROOT,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=PROJECT_ROOT,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            ).stdout.strip()
        )
    except (OSError, subprocess.CalledProcessError):
        commit = "unknown"
        dirty = True
    return {"commit": commit, "working_tree_dirty": dirty}


def _suite_counts() -> dict[str, int]:
    """Read the published case counts from the formal execution shards."""
    counts: dict[str, int] = {}
    for filename in (
        "wpbench-offline-preflight-v1.json",
        "wpbench-controlled-execution-v1.json",
        "wpbench-lite-execution-v1.json",
    ):
        path = WPBENCH_ROOT / "suites" / filename
        payload = json.loads(path.read_text(encoding="utf-8"))
        counts[filename] = len(payload.get("cases", []))
    return counts


def create_manifest(*, test_summary: str) -> dict[str, Any]:
    """Create the complete formal baseline manifest in memory."""
    entries = collect_entries()
    groups: dict[str, dict[str, Any]] = {}
    for group in sorted({item["group"] for item in entries}):
        group_entries = [item for item in entries if item["group"] == group]
        groups[group] = {
            "file_count": len(group_entries),
            "sha256": _aggregate(group_entries),
        }
    return {
        "schema_version": "1.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "project": "WPAgent V4 / WPBench v1.0",
        "git": _git_state(),
        "scope_policy": {
            "excluded": [
                "generated caches",
                "wpbench/runs",
                "mutable progress documentation",
                "raw credentials",
            ],
            "user_config_hash_mode": "redacted_yaml",
        },
        "suite_case_counts": _suite_counts(),
        "verification": {
            "test_command": "python -m pytest wpbench/tests -q",
            "test_summary": test_summary,
        },
        "groups": groups,
        "file_count": len(entries),
        "source_sha256": _aggregate(entries),
        "files": entries,
    }


def write_manifest(*, test_summary: str, path: Path = DEFAULT_MANIFEST_PATH) -> Path:
    """Persist one deterministic baseline description."""
    manifest = create_manifest(test_summary=test_summary)
    path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def verify_manifest(path: Path = DEFAULT_MANIFEST_PATH) -> dict[str, Any]:
    """Fail when any frozen file is missing, added, or changed."""
    expected = json.loads(path.read_text(encoding="utf-8"))
    current_entries = collect_entries()
    expected_by_path = {item["path"]: item for item in expected.get("files", [])}
    current_by_path = {item["path"]: item for item in current_entries}

    missing = sorted(set(expected_by_path) - set(current_by_path))
    unexpected = sorted(set(current_by_path) - set(expected_by_path))
    changed = sorted(
        relative
        for relative in set(expected_by_path) & set(current_by_path)
        if expected_by_path[relative]["sha256"] != current_by_path[relative]["sha256"]
        or expected_by_path[relative].get("hash_mode")
        != current_by_path[relative].get("hash_mode")
    )
    actual_hash = _aggregate(current_entries)
    valid = (
        not missing
        and not unexpected
        and not changed
        and actual_hash == expected.get("source_sha256")
    )
    report = {
        "valid": valid,
        "manifest": str(path),
        "file_count": len(current_entries),
        "source_sha256": actual_hash,
        "missing": missing,
        "unexpected": unexpected,
        "changed": changed,
    }
    if not valid:
        raise RuntimeError(
            "WPBench freeze verification failed: "
            + json.dumps(report, ensure_ascii=False)
        )
    return report


def main() -> None:
    """Expose explicit create and verify commands for formal runs."""
    parser = argparse.ArgumentParser(description="Create or verify WPBench freeze data.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    create_parser = subparsers.add_parser("create", help="Create freeze_manifest.json")
    create_parser.add_argument(
        "--test-summary",
        required=True,
        help="Exact pytest result recorded immediately before freezing.",
    )
    subparsers.add_parser("verify", help="Verify the current source baseline")
    args = parser.parse_args()

    if args.command == "create":
        output = write_manifest(test_summary=args.test_summary)
        print(f"WPBench freeze manifest created: {output}")
        return
    report = verify_manifest()
    print(
        "WPBench freeze verified: "
        f"files={report['file_count']} source_sha256={report['source_sha256']}"
    )


if __name__ == "__main__":
    main()
