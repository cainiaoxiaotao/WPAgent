"""Tests for deterministic Model A and Model B pairing."""

from microclimate_ai.data.matching import build_model_a_groups, build_model_b_groups
from microclimate_ai.data.schemas import DataAsset


def _asset(
    asset_id: str,
    data_type: str,
    *,
    source: dict | None = None,
    metadata: dict | None = None,
) -> DataAsset:
    """Build a concise ready DataAsset fixture."""

    return DataAsset(
        asset_id=asset_id,
        data_type=data_type,
        path=f"/{asset_id}",
        source=source or {},
        metadata=metadata or {},
    )


def test_model_a_selects_smallest_dx_and_requires_complete_inputs() -> None:
    """Use internal resolution to choose the target instead of a fixed domain name."""

    target_times = [
        "2026-07-16T00:00:00Z",
        "2026-07-16T00:10:00Z",
        "2026-07-16T01:00:00Z",
    ]
    era5_times = [target_times[0], target_times[-1]]
    bbox = [103.0, 30.0, 105.0, 32.0]
    run_source = {
        "software_run_id": "run_wrf",
        "simulation_case_id": "case_1",
        "config_version_ids": ["cfg_1"],
        "input_artifact_ids": ["wps", "wrf"],
    }
    assets = [
        _asset("d01", "wrf_output", source=run_source, metadata={"domain_id": 1, "resolution": [9000, 9000], "time_range": [target_times[0], target_times[-1]], "time_values": target_times, "spatial_extent": bbox}),
        _asset("d03", "wrf_output", source=run_source, metadata={"domain_id": 3, "resolution": [1000, 1000], "time_range": [target_times[0], target_times[-1]], "time_values": target_times, "spatial_extent": bbox}),
        _asset("wps", "wps_namelist", source={"artifact_id": "wps", "simulation_case_id": "case_1", "config_version_id": "cfg_1"}),
        _asset("wrf", "wrf_namelist", source={"artifact_id": "wrf", "simulation_case_id": "case_1", "config_version_id": "cfg_1"}),
        _asset("era5_s", "era5_surface", metadata={"time_range": [era5_times[0], era5_times[-1]], "time_values": era5_times, "spatial_extent": [100, 20, 110, 40]}),
        _asset("era5_p", "era5_pressure_level", metadata={"time_range": [era5_times[0], era5_times[-1]], "time_values": era5_times, "spatial_extent": [100, 20, 110, 40]}),
        _asset("dem", "terrain", metadata={"spatial_extent": [100, 20, 110, 40]}),
        _asset("land", "landuse", metadata={"spatial_extent": [100, 20, 110, 40]}),
    ]

    group = build_model_a_groups(assets)[0]

    assert group.status == "matched"
    assert group.targets["wrf_output"] == ["d03"]
    assert group.inputs["era5_surface"] == ["era5_s"]


def test_model_b_uses_run_lineage_and_allows_dynamic_origin_difference() -> None:
    """Pair PALM files by run relation without requiring identical dynamic origin attrs."""

    start = "2026-07-16T00:00:00Z"
    end = "2026-07-16T00:10:00Z"
    run_source = {
        "software_run_id": "run_palm",
        "simulation_case_id": "case_2",
        "input_artifact_ids": ["dyn_art", "static_art", "cfg_art"],
    }
    grid = {"x": 100, "y": 100}
    assets = [
        _asset("out", "palm_output_3d", source=run_source, metadata={"time_range": [start, end], "grid_shape": grid, "origin": {"origin_lat": 30.5, "origin_lon": 104.1}}),
        _asset("dyn", "palm_dynamic_driver", source={"artifact_id": "dyn_art", "simulation_case_id": "case_2"}, metadata={"time_range": [start, end], "grid_shape": grid, "origin": {"origin_lat": 30.6, "origin_lon": 104.2}}),
        _asset("static", "palm_static_driver", source={"artifact_id": "static_art", "simulation_case_id": "case_2"}, metadata={"grid_shape": grid, "origin": {"origin_lat": 30.5, "origin_lon": 104.1}}),
        _asset("config", "palm_config", source={"artifact_id": "cfg_art", "simulation_case_id": "case_2"}),
    ]

    group = build_model_b_groups(assets)[0]

    assert group.status == "matched"
    assert group.inputs == {
        "palm_dynamic_driver": ["dyn"],
        "palm_static_driver": ["static"],
        "palm_config": ["config"],
    }
    assert group.targets == {"palm_output_3d": ["out"]}


def test_model_a_prefers_run_linked_output_over_published_copy() -> None:
    """Do not create another training sample from an unlinked copy of one timestep."""

    time_range = ["2026-07-16T00:00:00Z", "2026-07-16T00:00:00Z"]
    output_metadata = {
        "domain_id": 3,
        "resolution": [1000, 1000],
        "time_range": time_range,
        "spatial_extent": [103.0, 30.0, 105.0, 32.0],
        "grid_shape": [81, 81],
    }
    run_source = {
        "software_run_id": "run_wrf",
        "simulation_case_id": "case_1",
        "config_version_ids": ["cfg_wps", "cfg_wrf"],
        "input_artifact_ids": ["wps_art", "wrf_art"],
    }
    case_source = {"simulation_case_id": "case_1"}
    assets = [
        _asset("linked", "wrf_output", source=run_source, metadata=output_metadata),
        _asset("copy", "wrf_output", source=case_source, metadata=output_metadata),
        _asset("wps", "wps_namelist", source={**case_source, "artifact_id": "wps_art", "config_version_id": "cfg_wps"}),
        _asset("wrf", "wrf_namelist", source={**case_source, "artifact_id": "wrf_art", "config_version_id": "cfg_wrf"}),
        _asset("era5_s", "era5_surface", metadata={"time_range": time_range, "spatial_extent": [100, 20, 110, 40]}),
        _asset("era5_p", "era5_pressure_level", metadata={"time_range": time_range, "spatial_extent": [100, 20, 110, 40]}),
        _asset("dem", "terrain", metadata={"spatial_extent": [100, 20, 110, 40]}),
        _asset("land", "landuse", metadata={"spatial_extent": [100, 20, 110, 40]}),
    ]

    groups = build_model_a_groups(assets)

    assert len(groups) == 1
    assert groups[0].status == "matched"
    assert groups[0].targets["wrf_output"] == ["linked"]
