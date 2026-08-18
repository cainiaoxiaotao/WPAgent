from __future__ import annotations

from datetime import datetime
from pathlib import Path

from agent.tools.radar.tools import (
    _infer_case_time_window,
    _inspect_radar_stations,
    _preflight_radar_conversion,
    _remove_generated_radar_files,
)
from agent.tools.obsgrid.tools import _parse_little_r_reports
from agent.tools.wrf.tools import _active_obs_domains
from app.data_sources.handlers.radar.cdwl import (
    CdwlRadarHandler,
    _station_file_token,
)
from app.data_sources.handlers.radar.little_r import write_little_r_file
from app.data_sources.handlers.radar.obs_domain import (
    validate_obs_domain,
    write_obs_domain,
)
from app.services.namelist_renderer import NamelistRenderer
from app.services.namelist_schemas import NamelistRequest


def _level(height: float, pressure: float = 900.0) -> dict:
    return {
        "height_msl": height,
        "pressure_hpa": pressure,
        "wind_speed": 5.0,
        "wind_direction": 270.0,
        "u": 5.0,
        "v": 0.0,
    }


def _write_cdwl_csv(
    path: Path,
    *,
    lat: float,
    lon: float,
    alt: float,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n"
        f"型号:激光雷达,纬度:{lat},经度:{lon},海拔:{alt},\n"
        "\n"
        "Distance,v,SNR,SGL,bw,CFAR,CNR,IVF,wind_speed,"
        "wind_direction,az_position,el_position\n"
        "100,1.0,20.0,,2.0,1.0,18.0,,5.0,270.0,0.0,30.0\n",
        encoding="utf-8",
    )


def test_little_r_round_trip_preserves_times_and_levels(tmp_path):
    profiles = {
        datetime(2026, 5, 22, 0, 0): [_level(900.0), _level(950.0)],
        datetime(2026, 5, 22, 0, 10): [_level(900.0)],
    }
    path = tmp_path / "radar.obs"
    write_little_r_file(path, "CDWL", 30.5, 104.3, 820.0, profiles)

    reports = _parse_little_r_reports(path)

    assert [report["timestamp"] for report in reports] == sorted(profiles)
    assert [len(report["levels"]) for report in reports] == [2, 1]


def test_obs_domain_matches_wrf_profiler_layout(tmp_path):
    reports = [
        {
            "timestamp": datetime(2026, 5, 22, 0, 0),
            "lat": 30.5,
            "lon": 104.3,
            "elevation": 820.0,
            "levels": [_level(900.0), _level(950.0, 895.0)],
        },
        {
            "timestamp": datetime(2026, 5, 22, 0, 10),
            "lat": 30.5,
            "lon": 104.3,
            "elevation": 820.0,
            "levels": [_level(900.0)],
        },
    ]
    path = tmp_path / "OBS_DOMAIN401"

    result = write_obs_domain(path, domain=4, reports=reports)
    validation = validate_obs_domain(path)
    lines = path.read_text(encoding="ascii").splitlines()

    assert result["num_reports"] == 2
    assert validation["valid"] is True
    assert lines[0] == " 20260522000000"
    assert float(lines[4].split()[0]) == 90000.0
    assert float(lines[4].split()[7]) == 129.0
    assert float(lines[4].split()[9]) == 129.0


def test_active_obs_domains_are_one_based():
    assert _active_obs_domains("obs_nudge_opt = 0, 0, 0, 1,") == [4]
    assert _active_obs_domains("obs_nudge_opt = 1, 0, 1,") == [1, 3]


def test_namelist_renders_complete_fdda_controls():
    request = NamelistRequest(
        simulation_start="2026-05-22 00:00:00",
        simulation_end="2026-05-22 02:00:00",
        wrf_max_domain_count=4,
        obs_nudge_opt=[0, 0, 0, 1],
        obs_nudge_wind=[0, 0, 0, 1],
    )

    rendered = NamelistRenderer().render(request).namelist_input

    assert "{{" not in rendered
    assert "auxinput11_interval" in rendered
    assert "auxinput11_end_h                    = 0, 0, 0, 2" in rendered
    assert "fdda_end             = 0, 0, 0, 120" in rendered
    assert "obs_ipf_nudob        = .true." in rendered


def test_radar_inventory_keeps_all_stations(tmp_path):
    first = (
        tmp_path
        / "station-a"
        / "20260522"
        / "RADAR_Z_RADR_I_station-a_20260522000000_P_CDWL_PPI.csv"
    )
    second = (
        tmp_path
        / "station-b"
        / "20260522"
        / "RADAR_Z_RADR_I_station-b_20260522000000_P_CDWL_PPI.csv"
    )
    _write_cdwl_csv(first, lat=30.0, lon=104.0, alt=500.0)
    _write_cdwl_csv(second, lat=31.0, lon=105.0, alt=600.0)

    stations = _inspect_radar_stations(
        sorted(tmp_path.rglob("*.csv")),
        "Asia/Shanghai",
    )

    assert [station["station_id"] for station in stations] == [
        "station-a",
        "station-b",
    ]
    assert stations[0]["lat"] == 30.0
    assert stations[1]["lon"] == 105.0
    assert stations[0]["utc_time_start"] == "2026-05-21T16:00:00"


def test_radar_conversion_filters_by_current_domain(tmp_path):
    first = (
        tmp_path
        / "station-a"
        / "20260522"
        / "RADAR_Z_RADR_I_station-a_20260522000000_P_CDWL_PPI.csv"
    )
    second = (
        tmp_path
        / "station-b"
        / "20260522"
        / "RADAR_Z_RADR_I_station-b_20260522000000_P_CDWL_PPI.csv"
    )
    _write_cdwl_csv(first, lat=30.0, lon=104.0, alt=500.0)
    _write_cdwl_csv(second, lat=31.0, lon=105.0, alt=600.0)
    progress: list[tuple[int, int]] = []

    result = CdwlRadarHandler().fetch(
        {},
        {
            "data_dir": str(tmp_path),
            "source_timezone": "Asia/Shanghai",
            "time_start": "2026-05-21T16:00:00",
            "time_end": "2026-05-21T16:00:00",
            "domain_bbox": [29.5, 103.5, 30.5, 104.5],
            "_progress_callback": lambda current, total: progress.append(
                (current, total)
            ),
        },
        str(tmp_path / "output"),
    )

    assert result.status == "succeeded"
    assert result.data["station_count"] == 1
    assert result.data["stations"][0]["station_id"] == "station-a"
    assert result.data["time_range"]["start"] == "2026-05-21T16:00:00"
    assert result.data["source_timezone"] == "Asia/Shanghai"
    assert result.data["filtered_files"]["space"] == 1
    assert result.data["selected_csvs"] == 1
    assert progress[-1] == (1, 1)


def test_radar_conversion_progress_counts_only_selected_time_files(tmp_path):
    selected = (
        tmp_path
        / "station-a"
        / "20260522"
        / "RADAR_Z_RADR_I_station-a_20260522080000_P_CDWL_PPI.csv"
    )
    outside_time = (
        tmp_path
        / "station-a"
        / "20260716"
        / "RADAR_Z_RADR_I_station-a_20260716080000_P_CDWL_PPI.csv"
    )
    _write_cdwl_csv(selected, lat=30.0, lon=104.0, alt=500.0)
    _write_cdwl_csv(outside_time, lat=30.0, lon=104.0, alt=500.0)
    progress: list[tuple[int, int]] = []

    result = CdwlRadarHandler().fetch(
        {},
        {
            "data_dir": str(tmp_path),
            "source_timezone": "Asia/Shanghai",
            "time_start": "2026-05-22T00:00:00",
            "time_end": "2026-05-22T00:00:00",
            "_progress_callback": lambda current, total: progress.append(
                (current, total)
            ),
        },
        str(tmp_path / "output"),
    )

    assert result.status == "succeeded"
    assert result.data["total_csvs"] == 2
    assert result.data["selected_csvs"] == 1
    assert result.data["filtered_files"]["time"] == 1
    assert progress == [(1, 1)]


def test_case_time_inference_requires_explicit_timezone(tmp_path):
    case_dir = tmp_path / "case"
    case_dir.mkdir()
    (case_dir / "case.json").write_text(
        '{"metadata":{"target_time":'
        '"2026-05-22 00:00 - 2026-05-22 03:00"}}',
        encoding="utf-8",
    )

    assert _infer_case_time_window(case_dir) == (None, None)


def test_case_time_inference_converts_confirmed_timezone_to_utc(tmp_path):
    case_dir = tmp_path / "case"
    case_dir.mkdir()
    (case_dir / "case.json").write_text(
        '{"metadata":{'
        '"target_time":"2026-05-22 00:00 - 2026-05-22 03:00",'
        '"target_timezone":"Asia/Shanghai"}}',
        encoding="utf-8",
    )

    assert _infer_case_time_window(case_dir) == (
        datetime(2026, 5, 21, 16, 0),
        datetime(2026, 5, 21, 19, 0),
    )


def test_radar_preflight_blocks_missing_target_date_and_ignores_july(tmp_path):
    may_file = (
        tmp_path
        / "station-a"
        / "20260522"
        / "RADAR_Z_RADR_I_station-a_20260522080000_P_CDWL_PPI.csv"
    )
    july_file = (
        tmp_path
        / "station-a"
        / "20260716"
        / "RADAR_Z_RADR_I_station-a_20260716080000_P_CDWL_PPI.csv"
    )
    _write_cdwl_csv(may_file, lat=30.0, lon=104.0, alt=500.0)
    _write_cdwl_csv(july_file, lat=30.0, lon=104.0, alt=500.0)

    result = _preflight_radar_conversion(
        data_dir=str(tmp_path),
        source_timezone="Asia/Shanghai",
        station_ids=["station-a"],
        domain_bbox=[29.0, 103.0, 31.0, 105.0],
        required_start=datetime(2026, 5, 22, 0, 0),
        required_end=datetime(2026, 5, 23, 12, 0),
    )

    assert result["ok"] is False
    assert result["reason"] == "time_coverage_insufficient"
    assert result["coverage"]["available_utc_dates"] == ["2026-05-22"]
    assert result["coverage"]["missing_utc_dates"] == ["2026-05-23"]
    assert result["coverage"]["ignored_outside_target_utc_dates"] == [
        "2026-07-16"
    ]
    assert result["coverage"]["data_end"] == "2026-05-22T00:00:00"


def test_radar_preflight_excludes_station_with_only_outside_dates(tmp_path):
    may_file = (
        tmp_path
        / "station-a"
        / "20260522"
        / "RADAR_Z_RADR_I_station-a_20260522080000_P_CDWL_PPI.csv"
    )
    july_file = (
        tmp_path
        / "station-b"
        / "20260716"
        / "RADAR_Z_RADR_I_station-b_20260716080000_P_CDWL_PPI.csv"
    )
    _write_cdwl_csv(may_file, lat=30.0, lon=104.0, alt=500.0)
    _write_cdwl_csv(july_file, lat=30.1, lon=104.1, alt=600.0)

    result = _preflight_radar_conversion(
        data_dir=str(tmp_path),
        source_timezone="Asia/Shanghai",
        station_ids=[],
        domain_bbox=[29.0, 103.0, 31.0, 105.0],
        required_start=datetime(2026, 5, 22, 0, 0),
        required_end=datetime(2026, 5, 22, 0, 0),
    )

    assert result["ok"] is True
    assert result["selected_station_ids"] == ["station-a"]
    assert result["excluded_by_time"] == ["station-b"]


def test_radar_preflight_accepts_combined_station_date_coverage(tmp_path):
    first = (
        tmp_path
        / "station-a"
        / "20260522"
        / "RADAR_Z_RADR_I_station-a_20260522080000_P_CDWL_PPI.csv"
    )
    second = (
        tmp_path
        / "station-b"
        / "20260523"
        / "RADAR_Z_RADR_I_station-b_20260523200000_P_CDWL_PPI.csv"
    )
    _write_cdwl_csv(first, lat=30.0, lon=104.0, alt=500.0)
    _write_cdwl_csv(second, lat=30.1, lon=104.1, alt=600.0)

    result = _preflight_radar_conversion(
        data_dir=str(tmp_path),
        source_timezone="Asia/Shanghai",
        station_ids=[],
        domain_bbox=[29.0, 103.0, 31.0, 105.0],
        required_start=datetime(2026, 5, 22, 0, 0),
        required_end=datetime(2026, 5, 23, 12, 0),
    )

    assert result["ok"] is True
    assert result["coverage"]["missing_utc_dates"] == []
    assert result["selected_station_ids"] == ["station-a", "station-b"]


def test_radar_handler_uses_short_filename_for_long_station_id(tmp_path):
    station_id = "425d5483-5a7d-6ae3-d96a-5add690d97d9"
    source = (
        tmp_path
        / station_id
        / "20260522"
        / f"RADAR_Z_RADR_I_{station_id}_20260522080000_P_CDWL_PPI.csv"
    )
    _write_cdwl_csv(source, lat=30.0, lon=104.0, alt=500.0)
    output_dir = tmp_path / "output"

    result = CdwlRadarHandler().fetch(
        {},
        {
            "data_dir": str(tmp_path / station_id),
            "source_timezone": "Asia/Shanghai",
            "time_start": "2026-05-22T00:00:00",
            "time_end": "2026-05-22T00:00:00",
        },
        str(output_dir),
    )

    assert result.status == "succeeded"
    obs_path = Path(result.files[0])
    assert obs_path.exists()
    assert station_id not in obs_path.name
    assert _station_file_token(station_id) in obs_path.name
    assert result.data["stations"][0]["station_id"] == station_id
    assert not list(tmp_path.glob(".output.staging-*"))


def test_radar_failure_cleanup_removes_only_generated_files(tmp_path):
    obs_path = tmp_path / "radar_station_20260522_000000.obs"
    metadata_path = tmp_path / "radar_metadata.json"
    unrelated_path = tmp_path / "notes.txt"
    for path in (obs_path, metadata_path, unrelated_path):
        path.write_text("test", encoding="utf-8")

    _remove_generated_radar_files([
        str(obs_path),
        str(metadata_path),
        str(unrelated_path),
    ])

    assert not obs_path.exists()
    assert not metadata_path.exists()
    assert unrelated_path.exists()
