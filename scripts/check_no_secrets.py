"""Lightweight repository secret scanner for WPAgent.

This script intentionally stays dependency-free so it can run in GitHub Actions
before the Python environment is fully installed.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

SECRET_PATTERNS = [
    ("openai_style_api_key", re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b")),
    ("tavily_api_key", re.compile(r"\btvly-[A-Za-z0-9_\-]{16,}\b")),
    ("private_server_ip", re.compile(r"\b10\.130\.\d{1,3}\.\d{1,3}\b")),
    ("private_username", re.compile(r"\bzuofengtao\b", re.IGNORECASE)),
]

SKIP_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".pdf",
    ".nc",
    ".grib",
    ".grb",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".exe",
    ".dll",
    ".so",
}

SKIP_PARTS = {
    ".git",
    ".pytest_cache",
    "__pycache__",
    "node_modules",
    "dist",
}


def _repo_files() -> list[Path]:
    """Return tracked and untracked files that are not ignored by Git."""
    output = subprocess.check_output(
        ["git", "ls-files", "-co", "--exclude-standard"],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    return [ROOT / line for line in output.splitlines() if line.strip()]


def _should_scan(path: Path) -> bool:
    """Return whether a file is safe and useful to scan as text."""
    if path.suffix.lower() in SKIP_SUFFIXES:
        return False
    return not any(part in SKIP_PARTS for part in path.parts)


def _scan_file(path: Path) -> list[str]:
    """Scan one file and return formatted findings."""
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []

    findings: list[str] = []
    rel = path.relative_to(ROOT)
    for line_number, line in enumerate(text.splitlines(), 1):
        for name, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                snippet = line.strip()[:160]
                findings.append(f"{rel}:{line_number}: {name}: {snippet}")
    return findings


def main() -> int:
    """Run the scanner and return a shell-friendly exit code."""
    findings: list[str] = []
    for path in _repo_files():
        if path.is_file() and _should_scan(path):
            findings.extend(_scan_file(path))

    if findings:
        print("Potential secrets or private environment markers were found:")
        for finding in findings:
            print(f"  {finding}")
        return 1

    print("No obvious secrets found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
