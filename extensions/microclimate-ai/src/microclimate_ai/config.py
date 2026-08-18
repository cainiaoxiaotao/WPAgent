"""Configuration loading for source discovery."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(slots=True)
class ExternalSource:
    """Describe one explicitly typed external data directory."""

    path: Path
    data_type: str


@dataclass(slots=True)
class SplitConfig:
    """Control deterministic leakage-safe dataset partitioning."""

    seed: int = 2026
    train_ratio: float = 0.7
    validation_ratio: float = 0.15
    test_ratio: float = 0.15
    group_spatiotemporal_overlap: bool = True


@dataclass(slots=True)
class SourceConfig:
    """Hold all roots used by the discovery process."""

    wpagent_projects_dir: Path
    external_sources: list[ExternalSource] = field(default_factory=list)
    output_dir: Path = Path("workspace")
    split: SplitConfig = field(default_factory=SplitConfig)


def _resolve_path(value: str | Path, base_dir: Path) -> Path:
    """Resolve a configured path relative to the configuration file."""

    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base_dir / path
    return path.resolve()


def _source_entries(
    values: list[str | dict[str, Any]] | None,
    default_type: str,
    base_dir: Path,
) -> list[ExternalSource]:
    """Normalize string and mapping directory entries into one structure."""

    entries: list[ExternalSource] = []
    for value in values or []:
        if isinstance(value, str):
            path_value = value
            data_type = default_type
        elif isinstance(value, dict):
            path_value = str(value.get("path", "")).strip()
            data_type = str(value.get("data_type", default_type)).strip()
        else:
            raise ValueError(f"Unsupported source directory entry: {value!r}")
        if not path_value:
            raise ValueError(f"Source directory path is empty: {value!r}")
        entries.append(
            ExternalSource(
                path=_resolve_path(path_value, base_dir),
                data_type=data_type,
            )
        )
    return entries


def load_source_config(path: str | Path) -> SourceConfig:
    """Load and validate source discovery configuration from YAML."""

    config_path = Path(path).expanduser().resolve()
    payload = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    sources = payload.get("sources") or {}
    projects_value = sources.get("wpagent_projects_dir")
    if not projects_value:
        raise ValueError("sources.wpagent_projects_dir is required")

    external_sources: list[ExternalSource] = []
    external_sources.extend(
        _source_entries(sources.get("era5_dirs"), "era5_auto", config_path.parent)
    )
    external_sources.extend(
        _source_entries(sources.get("wps_geog_dirs"), "wps_geog", config_path.parent)
    )
    external_sources.extend(
        _source_entries(sources.get("terrain_dirs"), "terrain", config_path.parent)
    )
    external_sources.extend(
        _source_entries(sources.get("landuse_dirs"), "landuse", config_path.parent)
    )

    output_value = payload.get("output_dir", "../workspace")
    split_payload = payload.get("split") or {}
    split = SplitConfig(
        seed=int(split_payload.get("seed", 2026)),
        train_ratio=float(split_payload.get("train_ratio", 0.7)),
        validation_ratio=float(split_payload.get("validation_ratio", 0.15)),
        test_ratio=float(split_payload.get("test_ratio", 0.15)),
        group_spatiotemporal_overlap=bool(
            split_payload.get("group_spatiotemporal_overlap", True)
        ),
    )
    ratio_sum = split.train_ratio + split.validation_ratio + split.test_ratio
    if any(
        ratio < 0
        for ratio in (split.train_ratio, split.validation_ratio, split.test_ratio)
    ) or abs(ratio_sum - 1.0) > 1e-6:
        raise ValueError("split ratios must be non-negative and sum to 1")
    return SourceConfig(
        wpagent_projects_dir=_resolve_path(projects_value, config_path.parent),
        external_sources=external_sources,
        output_dir=_resolve_path(output_value, config_path.parent),
        split=split,
    )
