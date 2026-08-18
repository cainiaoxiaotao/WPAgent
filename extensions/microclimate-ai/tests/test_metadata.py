"""Tests for content-based file recognition."""

from pathlib import Path
import json

import netCDF4
import numpy as np

from microclimate_ai.data.metadata import inspect_file


def _write_wrf_file(path: Path) -> None:
    """Create a minimal extensionless WRF output fixture."""

    with netCDF4.Dataset(path, "w") as dataset:
        dataset.createDimension("Time", 1)
        dataset.createDimension("DateStrLen", 19)
        dataset.createDimension("south_north", 2)
        dataset.createDimension("west_east", 3)
        dataset.TITLE = "OUTPUT FROM WRF V4"
        dataset.GRID_ID = 4
        dataset.DX = 1000.0
        dataset.DY = 1000.0
        times = dataset.createVariable("Times", "S1", ("Time", "DateStrLen"))
        times[:] = netCDF4.stringtochar(np.asarray(["2026-07-16_00:00:00"], dtype="S19"))
        lat = dataset.createVariable("XLAT", "f4", ("Time", "south_north", "west_east"))
        lon = dataset.createVariable("XLONG", "f4", ("Time", "south_north", "west_east"))
        lat[0] = [[30.0, 30.0, 30.0], [31.0, 31.0, 31.0]]
        lon[0] = [[103.0, 104.0, 105.0], [103.0, 104.0, 105.0]]


def test_extensionless_wrf_output_uses_internal_metadata(tmp_path: Path) -> None:
    """Recognize WRF output without relying on an .nc extension or filename time."""

    path = tmp_path / "wrfout_d04_arbitrary_name"
    _write_wrf_file(path)

    data_type, metadata, status, issues = inspect_file(path, "wrf_output")

    assert data_type == "wrf_output"
    assert status == "ready"
    assert issues == []
    assert metadata["domain_id"] == 4
    assert metadata["resolution"] == [1000.0, 1000.0]
    assert metadata["time_range"] == [
        "2026-07-16T00:00:00Z",
        "2026-07-16T00:00:00Z",
    ]
    assert metadata["spatial_extent"] == [103.0, 30.0, 105.0, 31.0]
    json.dumps(metadata)


def test_palm_drivers_are_recognized_from_content(tmp_path: Path) -> None:
    """Distinguish PALM dynamic and static drivers without requiring .nc suffixes."""

    dynamic_path = tmp_path / "case_dynamic"
    with netCDF4.Dataset(dynamic_path, "w") as dataset:
        dataset.createDimension("time", 2)
        dataset.createDimension("x", 3)
        dataset.createDimension("y", 2)
        dataset.origin_time = "2026-07-16 00:00:00 +00"
        time = dataset.createVariable("time", "f8", ("time",))
        time.units = "seconds"
        time[:] = [0, 3600]
        dataset.createVariable("init_atmosphere_pt", "f4", ("time", "y", "x"))

    static_path = tmp_path / "case_static"
    with netCDF4.Dataset(static_path, "w") as dataset:
        dataset.createDimension("x", 3)
        dataset.createDimension("y", 2)
        dataset.origin_lat = 30.5
        dataset.origin_lon = 104.1
        dataset.origin_x = 0.0
        dataset.origin_y = 0.0

    dynamic_type, dynamic_metadata, status, _ = inspect_file(
        dynamic_path, "palm_dynamic_driver"
    )
    static_type, _, static_status, _ = inspect_file(
        static_path, "palm_static_driver"
    )

    assert dynamic_type == "palm_dynamic_driver"
    assert status == "ready"
    assert dynamic_metadata["time_range"] == [
        "2026-07-16T00:00:00Z",
        "2026-07-16T01:00:00Z",
    ]
    assert static_type == "palm_static_driver"
    assert static_status == "ready"
