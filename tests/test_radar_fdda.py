from __future__ import annotations

from datetime import datetime

from agent.tools.obsgrid_tools import _parse_little_r_reports
from agent.tools.wrf_tools import _active_obs_domains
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
    assert "fdda_end             = 0, 0, 0, 2" in rendered
    assert "obs_ipf_nudob        = .true." in rendered
