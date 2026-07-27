from __future__ import annotations

from types import SimpleNamespace

from agent.tools.wrf.tools import _resolve_local_wrfout
from app.common.artifact import ArtifactManager


def test_resolve_wrfout_uses_artifact_location_and_windows_safe_time(tmp_path, monkeypatch):
    output_dir = tmp_path / "wrf_output" / "wrf"
    output_dir.mkdir(parents=True)
    expected = output_dir / "wrfout_d04_2026-05-22_12_00_00"
    expected.write_bytes(b"netcdf")
    artifact = SimpleNamespace(
        artifact_id="artifact_wrf_output",
        artifact_type="wrf_output",
        locations=[{"kind": "local_directory", "path": str(tmp_path / "wrf_output")}],
        created_at="2026-07-22T12:00:00",
    )
    monkeypatch.setattr(
        ArtifactManager,
        "list_artifacts",
        lambda *args, **kwargs: [artifact],
    )

    resolved, source = _resolve_local_wrfout(
        file_path="",
        domain=4,
        time_value="2026-05-22_12:00:00",
        project_id="proj_test",
        conversation_id="conv_test",
        simulation_case_id="sim_test",
        artifact_id="",
        software_run_id="",
    )

    assert resolved == expected
    assert source == "artifact:artifact_wrf_output"


def test_resolve_wrfout_does_not_guess_unrelated_path(tmp_path):
    missing = tmp_path / "guessed" / "wrfout_d01_2026-05-22_06:00:00"

    resolved, reason = _resolve_local_wrfout(
        file_path=str(missing),
        domain=1,
        time_value="2026-05-22_06:00:00",
        project_id="",
        conversation_id="",
        simulation_case_id="",
        artifact_id="",
        software_run_id="",
    )

    assert resolved is None
    assert "没有找到匹配的本地 wrfout" in reason
