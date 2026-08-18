"""Convenience wrapper for source discovery without package installation."""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from microclimate_ai.cli import main  # noqa: E402


if __name__ == "__main__":
    main()

