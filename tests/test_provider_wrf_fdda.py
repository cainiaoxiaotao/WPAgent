from __future__ import annotations

from pathlib import Path

from app.functions.provider_wrf import _prepare_fdda_inputs, _safe_local_filename


def test_safe_local_filename_replaces_windows_invalid_chars():
    remote_name = "met_em.d04.2026-05-22_12:00:00.nc"

    safe_name = _safe_local_filename(remote_name)

    assert safe_name == "met_em.d04.2026-05-22_12_00_00.nc"
    assert ":" not in safe_name
    Path(safe_name)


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

    from agent.tools.obsgrid_tools import _handle_prepare_radar_obsgrid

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
