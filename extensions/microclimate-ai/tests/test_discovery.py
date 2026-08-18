"""Tests for WPAgent registry discovery boundaries."""

import json
from pathlib import Path

from microclimate_ai.config import ExternalSource, SourceConfig
from microclimate_ai.data.discovery import (
    _effective_artifact_hint,
    _is_declared_palm_output,
    _with_collected_run_location,
    discover_assets,
)


def test_non_artifact_registry_is_ignored(tmp_path: Path) -> None:
    """Ignore ConfigVersion registries that share the registry.json filename."""

    registry = tmp_path / "case" / "config_versions" / "registry.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
    config = SourceConfig(wpagent_projects_dir=tmp_path)

    assert discover_assets(config) == []


def test_relative_artifact_locations_are_resolved_from_wpagent_root(
    tmp_path: Path,
) -> None:
    """Interpret lifecycle paths relative to code/V4, not the shell directory."""

    wpagent_root = tmp_path / "V4"
    projects_dir = wpagent_root / "data" / "projects"
    case_dir = projects_dir / "project" / "conversation" / "case"
    artifact_dir = case_dir / "artifacts"
    artifact_dir.mkdir(parents=True)
    namelist = artifact_dir / "namelist.wps"
    namelist.write_text("&share\n max_dom = 1,\n/\n", encoding="utf-8")
    relative_location = namelist.relative_to(wpagent_root)
    (artifact_dir / "registry.json").write_text(
        json.dumps(
            {
                "art_test": {
                    "artifact_type": "wps_namelist",
                    "locations": [
                        {"kind": "local_file", "path": str(relative_location)}
                    ],
                }
            }
        ),
        encoding="utf-8",
    )

    assets = discover_assets(SourceConfig(wpagent_projects_dir=projects_dir))

    assert len(assets) == 1
    assert Path(assets[0].path) == namelist
    assert assets[0].data_type == "wps_namelist"


def test_wrf_run_download_location_is_recovered(tmp_path: Path) -> None:
    """Attach files collected by a run even when its Artifact remained remote-only."""

    case_dir = tmp_path / "case"
    collected = case_dir / "outputs" / "wrfout" / "swrun_test"
    collected.mkdir(parents=True)
    artifact = {
        "artifact_type": "wrf_output",
        "source": {"software_run_id": "swrun_test"},
        "locations": [{"kind": "remote_directory", "path": "/remote/run"}],
    }

    recovered = _with_collected_run_location(artifact, case_dir)

    assert recovered["locations"][-1] == {
        "kind": "local_directory",
        "path": str(collected),
    }


def test_palm_bundle_inputs_receive_their_actual_roles(tmp_path: Path) -> None:
    """Use the standard PALM INPUT directory to recover staged run inputs."""

    input_dir = tmp_path / "INPUT"
    input_dir.mkdir()

    assert _effective_artifact_hint(
        input_dir / "run_dynamic", "palm_output"
    ) == ("palm_dynamic_driver", "input")
    assert _effective_artifact_hint(
        input_dir / "run_static", "palm_output"
    ) == ("palm_static_driver", "input")
    assert _effective_artifact_hint(input_dir / "run_p3d", "palm_output") == (
        "palm_config",
        "input",
    )
    assert _effective_artifact_hint(input_dir / "run_rsw", "palm_output") == (
        "palm_auxiliary_input",
        "input",
    )


def test_wps_geog_directories_supply_terrain_and_landuse(tmp_path: Path) -> None:
    """Register WPS binary tiles directly without generating geo_em files."""

    for name, description, extra in (
        ("topo_5m", "global topography height", "units=\"meters MSL\""),
        ("modis_landuse_5m", "global land use", "mminlu=\"MODIS\""),
    ):
        directory = tmp_path / name
        directory.mkdir()
        (directory / "index").write_text(
            "\n".join(
                (
                    "projection=regular_ll",
                    "dx=0.0833333",
                    "dy=0.0833333",
                    "known_x=1",
                    "known_y=1",
                    "known_lat=-89.9583",
                    "known_lon=-179.9583",
                    "tile_x=600",
                    "tile_y=600",
                    "tile_z=1",
                    "wordsize=2",
                    f"description=\"{description}\"",
                    extra,
                )
            ),
            encoding="utf-8",
        )
        (directory / "00001-04800.00001-02400").write_bytes(b"tile")

    config = SourceConfig(
        wpagent_projects_dir=tmp_path / "projects",
        external_sources=[ExternalSource(path=tmp_path, data_type="wps_geog")],
    )
    assets = discover_assets(config)

    assert {asset.data_type for asset in assets} == {"terrain", "landuse"}
    assert all(asset.status == "ready" for asset in assets)
    assert all(asset.metadata["spatial_extent"] == [-180.0, -90.0, 180.0, 90.0] for asset in assets)


def test_reference_output_copy_is_not_attributed_to_current_palm_run() -> None:
    """Follow declared PALM outputs instead of every matching file in the directory."""

    artifact = {
        "metadata": {
            "output_files": ["/remote/OUTPUT/current_run_3d.000.nc"]
        }
    }

    assert _is_declared_palm_output(Path("current_run_3d.000.nc"), artifact)
    assert not _is_declared_palm_output(Path("baseline_3d.nc"), artifact)
    assert _is_declared_palm_output(
        Path("fallback_ts.000.nc"),
        {"metadata": {}},
        ["/remote/OUTPUT/fallback_ts.000.nc"],
    )
