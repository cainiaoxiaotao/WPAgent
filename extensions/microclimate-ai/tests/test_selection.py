"""Tests for duplicate removal and run-version selection."""

from microclimate_ai.data.schemas import DataAsset, FileGroup
from microclimate_ai.data.selection import select_group_versions


def _asset(asset_id: str, data_type: str, fingerprint: str) -> DataAsset:
    """Create an asset with a stable recorded content fingerprint."""

    return DataAsset(
        asset_id=asset_id,
        data_type=data_type,
        path=f"/{asset_id}",
        metadata={
            "content_sha256": fingerprint,
            "file_size_bytes": 100,
            "resolution": [1000, 1000] if data_type == "wrf_output" else None,
            "domain_id": 4 if data_type == "wrf_output" else None,
        },
    )


def _group(match_id: str, config_id: str, target_ids: list[str], completed: str) -> FileGroup:
    """Create one equivalent WRF run candidate."""

    return FileGroup(
        match_id=match_id,
        model_type="model_a",
        inputs={"wrf_namelist": [config_id]},
        targets={"wrf_output": target_ids},
        source={
            "software_run_id": f"run_{match_id}",
            "software_run_completed_at": completed,
        },
        time_range=["2026-07-16T00:00:00Z", "2026-07-16T01:00:00Z"],
        spatial_extent=[103.0, 30.0, 105.0, 32.0],
    )


def test_equivalent_runs_keep_the_more_complete_version() -> None:
    """Exclude retries with the same inputs and target scope from formal groups."""

    assets = [
        _asset("cfg", "wrf_namelist", "same-config"),
        _asset("out_1", "wrf_output", "output-1"),
        _asset("out_2", "wrf_output", "output-2"),
    ]
    groups = [
        _group("old", "cfg", ["out_1"], "2026-07-16T01:00:00Z"),
        _group("new", "cfg", ["out_1", "out_2"], "2026-07-16T02:00:00Z"),
    ]

    selected, superseded = select_group_versions(groups, assets)

    assert [group.match_id for group in selected] == ["new"]
    assert [group.match_id for group in superseded] == ["old"]
    assert superseded[0].status == "superseded"
    assert superseded[0].source["selected_software_run_id"] == "run_new"


def test_different_configuration_content_remains_a_distinct_variant() -> None:
    """Do not merge physically different namelist experiments."""

    assets = [
        _asset("cfg_a", "wrf_namelist", "config-a"),
        _asset("cfg_b", "wrf_namelist", "config-b"),
        _asset("out", "wrf_output", "output"),
    ]
    groups = [
        _group("a", "cfg_a", ["out"], "2026-07-16T01:00:00Z"),
        _group("b", "cfg_b", ["out"], "2026-07-16T02:00:00Z"),
    ]

    selected, superseded = select_group_versions(groups, assets)

    assert {group.match_id for group in selected} == {"a", "b"}
    assert superseded == []
