"""Regression tests for full-period WRF metric extraction."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import xarray as xr

from app.functions.extract_metrics import extract_wrf_metrics


def _write_wrfout(path: Path, t2: float, u10: float, v10: float) -> None:
    """Write one minimal single-time WRF-like NetCDF file."""
    shape = (1, 2, 2)
    dataset = xr.Dataset(
        data_vars={
            "T2": (
                ("Time", "south_north", "west_east"),
                np.full(shape, t2),
            ),
            "Q2": (
                ("Time", "south_north", "west_east"),
                np.full(shape, 0.006),
            ),
            "U10": (
                ("Time", "south_north", "west_east"),
                np.full(shape, u10),
            ),
            "V10": (
                ("Time", "south_north", "west_east"),
                np.full(shape, v10),
            ),
            "PSFC": (
                ("Time", "south_north", "west_east"),
                np.full(shape, 90000.0),
            ),
        }
    )
    dataset.to_netcdf(path)


def test_extract_metrics_reads_every_file_and_time(tmp_path: Path):
    """Aggregate metrics must include every available output time."""
    _write_wrfout(
        tmp_path / "wrfout_d04_2026-05-22_12_00_00",
        t2=290.0,
        u10=3.0,
        v10=4.0,
    )
    _write_wrfout(
        tmp_path / "wrfout_d04_2026-05-22_12_10_00",
        t2=294.0,
        u10=0.0,
        v10=0.0,
    )

    result = extract_wrf_metrics(str(tmp_path), [4])
    domain = result["domains"]["d04"]

    assert domain["file_count"] == 2
    assert domain["time_steps"] == 2
    assert domain["time_range"] == {
        "start": "2026-05-22_12:00:00",
        "end": "2026-05-22_12:10:00",
    }
    assert len(domain["per_time"]) == 2
    assert domain["surface"]["T2"]["mean"] == 292.0
    assert domain["surface"]["WSPD10"]["mean"] == 2.5
    assert domain["initial_surface"]["WSPD10"]["mean"] == 5.0
    assert domain["final_surface"]["WSPD10"]["mean"] == 0.0
