from __future__ import annotations

from pathlib import Path

import numpy as np
import xarray as xr

from app.functions.validation.l3_checks import (
    _align_times,
    _wd_mae,
    run_l3_checks,
)


def _write_wrf_output(path: Path, timestamp: str) -> None:
    lat = np.array([[29.5, 29.5], [30.5, 30.5]], dtype=np.float32)
    lon = np.array([[103.5, 104.5], [103.5, 104.5]], dtype=np.float32)
    shape = (1, 2, 2)
    dataset = xr.Dataset(
        data_vars={
            "T2": (("Time", "south_north", "west_east"), np.full(shape, 300.0)),
            "U10": (("Time", "south_north", "west_east"), np.full(shape, -1.0)),
            "V10": (("Time", "south_north", "west_east"), np.full(shape, -2.0)),
            "COSALPHA": (("Time", "south_north", "west_east"), np.ones(shape)),
            "SINALPHA": (("Time", "south_north", "west_east"), np.zeros(shape)),
            "XLAT": (("Time", "south_north", "west_east"), lat[None, ...]),
            "XLONG": (("Time", "south_north", "west_east"), lon[None, ...]),
            "XTIME": (("Time",), np.array([np.datetime64(timestamp, "ns")])),
        },
        attrs={
            "START_DATE": "2026-05-22_00:00:00",
            "DX": 9000.0,
            "DY": 9000.0,
        },
    )
    dataset.to_netcdf(path)


def _write_era5(path: Path) -> None:
    times = np.array(
        ["2026-05-22T12:00:00", "2026-05-22T13:00:00"],
        dtype="datetime64[ns]",
    )
    lat = np.array([15.0, 29.0, 30.0, 31.0, 45.0])
    lon = np.array([85.0, 103.0, 104.0, 105.0, 125.0])
    shape = (2, 5, 5)
    u10 = np.full(shape, 1.0)
    v10 = np.full(shape, 2.0)
    t2m = np.full(shape, 280.0)
    u10[:, 1:4, 1:4] = -1.0
    v10[:, 1:4, 1:4] = -2.0
    t2m[:, 1:4, 1:4] = 300.0
    dataset = xr.Dataset(
        data_vars={
            "10u": (("time", "lat", "lon"), u10),
            "10v": (("time", "lat", "lon"), v10),
            "2t": (("time", "lat", "lon"), t2m),
        },
        coords={"time": times, "lat": lat, "lon": lon},
    )
    dataset.to_netcdf(path)


def test_align_times_keeps_wrf_and_era5_indices_separate() -> None:
    wrf = xr.Dataset(
        data_vars={
            "XTIME": (
                ("Time",),
                np.array(
                    ["2026-05-22T12:00:00", "2026-05-22T13:00:00"],
                    dtype="datetime64[ns]",
                ),
            ),
        },
        attrs={"START_DATE": "2026-05-22_00:00:00"},
    )
    era5 = xr.Dataset(
        coords={
            "time": np.array(
                [
                    "2026-05-22T00:00:00",
                    "2026-05-22T12:00:00",
                    "2026-05-22T13:00:00",
                ],
                dtype="datetime64[ns]",
            )
        }
    )

    assert _align_times(wrf, era5) == [(0, 1), (1, 2)]


def test_l3_uses_target_period_and_common_spatial_domain(tmp_path: Path) -> None:
    wrf_12 = tmp_path / "wrfout_d01_2026-05-22_12_00_00"
    wrf_13 = tmp_path / "wrfout_d01_2026-05-22_13_00_00"
    era5 = tmp_path / "era5.nc"
    _write_wrf_output(wrf_12, "2026-05-22T12:00:00")
    _write_wrf_output(wrf_13, "2026-05-22T13:00:00")
    _write_era5(era5)

    results = run_l3_checks(
        sim_path=[str(wrf_12), str(wrf_13)],
        obs_path=str(era5),
        stage="wrf",
        stage_config={},
        check_type="era5",
        checks=["surface_temperature", "surface_wind"],
        domain=1,
    )

    by_name = {result["check_name"]: result for result in results}
    assert by_name["surface_temperature"]["metrics"]["matched_time_steps"] == 2
    assert by_name["surface_temperature"]["metrics"]["mae_K"] == 0.0
    assert by_name["surface_wind"]["metrics"]["matched_time_steps"] == 2
    assert by_name["surface_wind"]["metrics"]["wspd_mae_ms"] == 0.0
    assert by_name["surface_wind"]["metrics"]["wd_mae_deg"] == 0.0
    assert by_name["surface_wind"]["metrics"]["wrf_wind_rotation_applied"] is True


def test_wind_direction_uses_circular_meteorological_difference() -> None:
    error = _wd_mae(
        np.array([1.0, -1.0]),
        np.array([0.0, 0.0]),
        np.array([1.0, -1.0]),
        np.array([0.0, 0.0]),
    )

    assert error == 0.0
