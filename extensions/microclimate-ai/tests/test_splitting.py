"""Tests for leakage-safe dataset partitioning."""

from microclimate_ai.config import SplitConfig
from microclimate_ai.data.schemas import FileGroup
from microclimate_ai.data.splitting import build_dataset_split


def _group(
    index: int,
    case_id: str,
    time_range: list[str],
    spatial_extent: list[float],
) -> FileGroup:
    """Create one selected file group for split tests."""

    return FileGroup(
        match_id=f"match_{index}",
        model_type="model_a",
        inputs={},
        targets={},
        source={
            "software_run_id": f"run_{index}",
            "simulation_case_id": case_id,
        },
        time_range=time_range,
        spatial_extent=spatial_extent,
    )


def test_spatiotemporal_overlap_keeps_different_cases_together() -> None:
    """Prevent overlapping cases from leaking across dataset boundaries."""

    groups = [
        _group(1, "case_a", ["2026-01-01T00:00:00Z", "2026-01-01T06:00:00Z"], [100, 20, 105, 25]),
        _group(2, "case_b", ["2026-01-01T03:00:00Z", "2026-01-01T09:00:00Z"], [104, 24, 110, 30]),
    ]

    manifest = build_dataset_split(groups, "model_a", SplitConfig())

    assert manifest["independent_unit_count"] == 1
    assert {item["split"] for item in manifest["assignments"]} == {"train"}
    assert manifest["status"] == "insufficient_independent_units"


def test_independent_units_create_all_three_splits_deterministically() -> None:
    """Create train, validation, and test only from independent units."""

    groups = [
        _group(
            index,
            f"case_{index}",
            [f"2026-01-{index:02d}T00:00:00Z", f"2026-01-{index:02d}T06:00:00Z"],
            [100 + index * 10, 20, 105 + index * 10, 25],
        )
        for index in range(1, 6)
    ]
    policy = SplitConfig(seed=42)

    first = build_dataset_split(groups, "model_a", policy)
    second = build_dataset_split(groups, "model_a", policy)

    assert first == second
    assert first["status"] == "ready"
    assert all(
        first["unit_counts"][name] > 0
        for name in ("train", "validation", "test")
    )
