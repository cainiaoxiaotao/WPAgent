from __future__ import annotations

from pathlib import Path

from app.functions.provider_wrf import (
    _V4_ROOT,
    _prepare_fdda_inputs,
    _prepare_wrf_mpi_layout,
    _safe_local_filename,
    _select_safe_mpi_layout,
    _verify_fdda_ingestion,
    _validate_geo_em_domain_gate,
    _validate_met_em_gate,
)


def test_safe_local_filename_replaces_windows_invalid_chars():
    remote_name = "met_em.d04.2026-05-22_12:00:00.nc"

    safe_name = _safe_local_filename(remote_name)

    assert safe_name == "met_em.d04.2026-05-22_12_00_00.nc"
    assert ":" not in safe_name
    Path(safe_name)


def test_met_em_gate_accepts_matching_remote_dimensions(tmp_path, monkeypatch):
    """metgrid 结果与当前 namelist 相符时，才允许继续到 real.exe。"""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "namelist.input").write_text("placeholder", encoding="utf-8")

    monkeypatch.setattr(
        "app.functions.namelist_pair_validation.parse_namelist_file",
        lambda _: {
            "domains": {
                "max_dom": 1,
                "e_we": 100,
                "e_sn": 100,
                "num_metgrid_levels": 37,
                "num_metgrid_soil_levels": 4,
            },
            "time_control": {
                "start_year": 2026,
                "start_month": 5,
                "start_day": 22,
                "start_hour": 12,
                "start_minute": 0,
                "start_second": 0,
                "end_year": 2026,
                "end_month": 5,
                "end_day": 22,
                "end_hour": 15,
                "end_minute": 0,
                "end_second": 0,
            },
        },
    )

    class FakeExecutor:
        def execute(self, command: str):
            if command.startswith("ls "):
                return (
                    0,
                    "/remote/WPS/met_em.d01.2026-05-22_12:00:00.nc\n"
                    "/remote/WPS/met_em.d01.2026-05-22_15:00:00.nc\n",
                    "",
                )
            return (
                0,
                "dimensions:\n"
                "    west_east = 99 ;\n"
                "    south_north = 99 ;\n"
                "    num_metgrid_levels = 37 ;\n"
                "    num_metgrid_soil_levels = 4 ;\n",
                "",
            )

    result = _validate_met_em_gate(FakeExecutor(), "/remote/WPS", config_dir)

    assert result["status"] == "succeeded"
    assert result["domains"] == [1]


def test_met_em_gate_stops_on_grid_mismatch(tmp_path, monkeypatch):
    """met_em 网格与 namelist 不一致时，必须阻止 real.exe。"""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "namelist.input").write_text("placeholder", encoding="utf-8")

    monkeypatch.setattr(
        "app.functions.namelist_pair_validation.parse_namelist_file",
        lambda _: {
            "domains": {"max_dom": 1, "e_we": 100, "e_sn": 100},
            "time_control": {},
        },
    )

    class FakeExecutor:
        def execute(self, command: str):
            if command.startswith("ls "):
                return 0, "/remote/WPS/met_em.d01.2026-05-22_12:00:00.nc\n", ""
            return 0, "dimensions:\n    west_east = 90 ;\n    south_north = 99 ;\n", ""

    result = _validate_met_em_gate(FakeExecutor(), "/remote/WPS", config_dir)

    assert result["status"] == "failed"
    assert "west_east=90" in result["error"]


def test_geo_em_domain_gate_accepts_real_center():
    """geogrid 产物中心满足案例目标时允许继续 WPS。"""
    class FakeExecutor:
        def execute(self, command: str):
            assert "geo_em.d04.nc" in command
            return 0, ":CEN_LAT = 30.54f ;\n:CEN_LON = 104.31f ;\n", ""

    result = _validate_geo_em_domain_gate(
        FakeExecutor(),
        "/remote/WPS",
        {
            "target_domain": "d04",
            "mode": "center",
            "latitude": 30.54,
            "longitude": 104.31,
            "tolerance_km": 2,
        },
    )

    assert result["status"] == "succeeded"
    assert result["offset_km"] < 1


def test_geo_em_domain_gate_rejects_real_center_offset():
    """真实 geo_em 中心错误时必须在后续 WPS/WRF 前终止。"""
    class FakeExecutor:
        def execute(self, command: str):
            assert "geo_em.d04.nc" in command
            return 0, ":CEN_LAT = 20.92197f ;\n:CEN_LON = 94.83612f ;\n", ""

    result = _validate_geo_em_domain_gate(
        FakeExecutor(),
        "/remote/WPS",
        {
            "target_domain": "d04",
            "mode": "center",
            "latitude": 30.54,
            "longitude": 104.31,
            "tolerance_km": 2,
        },
    )

    assert result["status"] == "failed"
    assert result["offset_km"] > 1000
    assert "from target" in result["error"]


def test_prepare_fdda_inputs_downloads_met_em_to_safe_local_name(tmp_path, monkeypatch):
    config_dir = tmp_path / "config"
    obs_dir = config_dir / "radar_obs"
    obs_dir.mkdir(parents=True)
    (obs_dir / "radar.obs").write_text("dummy", encoding="utf-8")
    (config_dir / "namelist.input").write_text(
        " &fdda\n obs_nudge_opt = 0, 0, 0, 1,\n /\n",
        encoding="utf-8",
    )

    class FakeExe:
        downloaded_to: Path | None = None

        def execute(self, command: str):
            assert "met_em.d04" in command
            return 0, "/remote/WPS/met_em.d04.2026-05-22_12:00:00.nc\n", ""

        def download_file(self, remote_path: str, local: Path):
            self.downloaded_to = local
            local.write_text("netcdf placeholder", encoding="utf-8")
            return True

    from agent.tools.obsgrid.tools import _handle_prepare_radar_obsgrid

    monkeypatch.setattr(
        _handle_prepare_radar_obsgrid,
        "entrypoint",
        lambda **kwargs: '{"status":"succeeded","file":"OBS_DOMAIN401"}',
    )

    fake = FakeExe()
    result = _prepare_fdda_inputs(fake, "/remote/WPS", config_dir)

    assert result["status"] == "succeeded"
    assert fake.downloaded_to is not None
    assert fake.downloaded_to.name == "met_em.d04.2026-05-22_12_00_00.nc"
    assert _V4_ROOT / "data" / "tmp" / "fdda" in fake.downloaded_to.parents


def test_select_safe_mpi_layout_respects_small_innermost_domain():
    """31x31 最内层不能使用 2x4 这类导致单方向少于 10 格点的分解。"""
    result = _select_safe_mpi_layout(
        [(100, 100), (70, 70), (61, 61), (31, 31)],
        max_ranks=8,
        min_patch_cells=10,
    )

    assert result == {"nproc_x": 2, "nproc_y": 3, "mpi_ranks": 6}


def test_prepare_wrf_mpi_layout_suggests_ranks_without_editing_namelist(tmp_path):
    """运行层只计算安全分解建议，不把 MPI 参数写入 namelist。"""
    namelist = tmp_path / "namelist.input"
    namelist.write_text(
        "&time_control\n"
        " run_hours = 9,\n"
        "/\n"
        "&domains\n"
        " max_dom = 4,\n"
        " e_we = 100, 70, 61, 31,\n"
        " e_sn = 100, 70, 61, 31,\n"
        "/\n",
        encoding="utf-8",
    )

    result = _prepare_wrf_mpi_layout(namelist, max_ranks=8)

    assert result["status"] == "succeeded"
    assert result["mpi_ranks"] == 6
    assert result["nproc_x"] == 2
    assert result["nproc_y"] == 3
    assert result["namelist_modified"] is False
    text = namelist.read_text(encoding="utf-8")
    assert "nproc_x" not in text
    assert "nproc_y" not in text


def test_fdda_verification_is_unconfirmed_without_observation_counts(tmp_path):
    """日志只确认 nudging 启用时保留证据缺口，但不把 WRF 主运行判失败。"""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "namelist.input").write_text(
        "&fdda\n obs_nudge_opt = 0, 0, 0, 1,\n/\n",
        encoding="utf-8",
    )

    class FakeExecutor:
        def execute(self, command: str):
            return 0, "OBSERVATION NUDGING IS ACTIVATED FOR MESH 4\n", ""

    result = _verify_fdda_ingestion(FakeExecutor(), "/remote/wrf", str(config_dir))

    assert result["enabled"] is True
    assert result["verified"] is False
    assert result["status"] == "unconfirmed"
    assert result["observations_read"] is None
    assert result["nudging_activated"] is True


def test_fdda_verification_preserves_explicit_zero_observation_count(tmp_path):
    """日志明确给出零时记录 confirmed_zero，不与证据缺失混淆。"""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "namelist.input").write_text(
        "&fdda\n obs_nudge_opt = 0, 0, 0, 1,\n/\n",
        encoding="utf-8",
    )

    class FakeExecutor:
        def execute(self, command: str):
            return 0, "OBSERVATION NUDGING IS ACTIVATED FOR MESH 4\nNSTA = 0\n", ""

    result = _verify_fdda_ingestion(FakeExecutor(), "/remote/wrf", str(config_dir))

    assert result["verified"] is False
    assert result["status"] == "confirmed_zero"
    assert result["observations_read"] == 0


def test_fdda_verification_is_confirmed_with_positive_observation_count(tmp_path):
    """日志出现正观测计数时确认 FDDA 观测读入。"""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "namelist.input").write_text(
        "&fdda\n obs_nudge_opt = 0, 0, 0, 1,\n/\n",
        encoding="utf-8",
    )

    class FakeExecutor:
        def execute(self, command: str):
            return 0, "OBSERVATION NUDGING IS ACTIVATED FOR MESH 4\nNSTA = 17\n", ""

    result = _verify_fdda_ingestion(FakeExecutor(), "/remote/wrf", str(config_dir))

    assert result["verified"] is True
    assert result["status"] == "confirmed"
    assert result["observations_read"] == 17
