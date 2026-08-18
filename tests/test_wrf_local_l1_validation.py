from __future__ import annotations

from pathlib import Path

import numpy as np
import xarray as xr

from app.functions.validation.configs import get_stage_config
from app.functions.validation.l2_checks import run_l2_checks
from app.functions.validation.local_checks import run_local_checks


def _write_wrfout(path: Path, value: float = 290.0) -> None:
    dataset = xr.Dataset(
        {
            "T2": (("Time", "south_north", "west_east"), np.full((1, 2, 2), value)),
            "U10": (("Time", "south_north", "west_east"), np.ones((1, 2, 2))),
            "V10": (("Time", "south_north", "west_east"), np.ones((1, 2, 2))),
            "PSFC": (("Time", "south_north", "west_east"), np.full((1, 2, 2), 95000.0)),
            "PBLH": (("Time", "south_north", "west_east"), np.full((1, 2, 2), 800.0)),
            "RAINC": (("Time", "south_north", "west_east"), np.zeros((1, 2, 2))),
            "RAINNC": (("Time", "south_north", "west_east"), np.ones((1, 2, 2))),
            "XLAT": (("Time", "south_north", "west_east"), np.full((1, 2, 2), 30.6)),
            "XLONG": (("Time", "south_north", "west_east"), np.full((1, 2, 2), 104.0)),
        }
    )
    dataset.to_netcdf(path)


def _wrf_config(expected_files: int) -> dict:
    config = get_stage_config("wrf")
    assert config is not None
    config = {**config, "local": dict(config["local"])}
    config["local"].update({
        "expected_files": expected_files,
        "expected_domains": [1, 2],
        "output_interval_seconds": 3600,
    })
    return config


def test_wrf_local_l1_checks_directory_with_real_checks(tmp_path: Path) -> None:
    for domain in (1, 2):
        _write_wrfout(tmp_path / f"wrfout_d{domain:02d}_2026-05-22_00_00_00")
        _write_wrfout(tmp_path / f"wrfout_d{domain:02d}_2026-05-22_01_00_00")
    (tmp_path / "rsl.error.0000").write_text(
        "d01 2026-05-22_01:00:00 SUCCESS COMPLETE WRF\n",
        encoding="utf-8",
    )

    results = run_local_checks(str(tmp_path), "wrf", _wrf_config(4))

    assert len(results) == 9
    assert all(result["passed"] for result in results)
    assert {result["check_name"] for result in results} >= {
        "files_exist",
        "file_count",
        "time_coverage",
        "netcdf_structure",
        "vars_present",
        "wrf_log_signal",
    }


def test_wrf_local_l1_rejects_incomplete_domain_time_coverage(tmp_path: Path) -> None:
    _write_wrfout(tmp_path / "wrfout_d01_2026-05-22_00_00_00")
    _write_wrfout(tmp_path / "wrfout_d01_2026-05-22_01_00_00")
    _write_wrfout(tmp_path / "wrfout_d02_2026-05-22_00_00_00")
    (tmp_path / "rsl.error.0000").write_text(
        "SUCCESS COMPLETE WRF\n",
        encoding="utf-8",
    )

    results = run_local_checks(str(tmp_path), "wrf", _wrf_config(4))
    by_name = {result["check_name"]: result for result in results}

    assert by_name["file_count"]["passed"] is False
    assert by_name["time_coverage"]["passed"] is False


def test_wrf_local_l1_accepts_single_file_input(tmp_path: Path) -> None:
    wrfout = tmp_path / "wrfout_d01_2026-05-22_00_00_00"
    _write_wrfout(wrfout)
    (tmp_path / "rsl.error.0000").write_text(
        "SUCCESS COMPLETE WRF\n",
        encoding="utf-8",
    )
    config = _wrf_config(1)
    config["local"]["expected_domains"] = [1]

    results = run_local_checks(str(wrfout), "wrf", config)

    assert results
    assert all(result["passed"] for result in results)


def test_wrf_l2_directory_aggregates_multiple_domains_and_times(tmp_path: Path) -> None:
    for domain in (1, 2):
        for hour in (0, 6, 12, 18, 23):
            _write_wrfout(
                tmp_path / f"wrfout_d{domain:02d}_2026-05-22_{hour:02d}_00_00",
                value=288.0 + hour / 6,
            )
    config = _wrf_config(10)
    config["local"]["sample_count_per_domain"] = 3

    results = run_l2_checks(
        str(tmp_path),
        "wrf",
        config,
        checks=["surface_fields"],
    )

    assert len(results) == 1
    assert results[0]["passed"] is True
    assert results[0]["details"]["sample_count"] == 6
    assert len(results[0]["details"]["sample_files"]) == 6
