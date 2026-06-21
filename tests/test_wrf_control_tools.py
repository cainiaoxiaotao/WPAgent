"""WRF control capability tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.tools import get_tool_names_for_groups
from agent.tools.control_tools import _handle_create_case
from agent.tools.wrf_control_tools import (
    _handle_generate_namelist,
    _handle_run_wrf,
    _handle_validate_namelist,
)
from app.common.artifact import ArtifactManager
from app.common.job import JobManager
from app.common.state import StateManager


@pytest.fixture
def tmp_root(tmp_path: Path) -> Path:
    root = tmp_path / "projects"
    root.mkdir()
    StateManager._projects_root = root
    yield root
    StateManager._projects_root = None


def _loads(raw: str) -> dict:
    return json.loads(raw)


def _create_case() -> None:
    metadata = {
        "location": {"center_lat": 30.67, "center_lon": 104.06},
        "time_range": {
            "start": "2024-07-10_00:00:00",
            "end": "2024-07-10_06:00:00",
        },
    }
    result = _loads(_handle_create_case.entrypoint(
        project_id="proj",
        case_id="case_001",
        metadata_json=json.dumps(metadata),
    ))
    assert result["status"] == "ok"


def test_generate_namelist_registers_artifact_and_files(tmp_root: Path):
    _create_case()

    result = _loads(_handle_generate_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        artifact_id="wrf_namelist_case_001_v1",
    ))

    assert result["status"] == "ready"
    artifact = ArtifactManager.get_artifact("proj", "case_001", "wrf_namelist_case_001_v1")
    assert artifact is not None
    manifest_path = Path(artifact.path)
    assert manifest_path.is_file()
    config_dir = Path(result["config_dir"])
    assert (config_dir / "namelist.wps").is_file()
    assert (config_dir / "namelist.input").is_file()
    assert (config_dir / "parameter_provenance.json").is_file()


def test_generate_namelist_rejects_bad_timestep(tmp_root: Path):
    _create_case()

    result = _loads(_handle_generate_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        config_json=json.dumps({"dx": [1000], "dy": [1000], "time_step": 180}),
    ))

    assert result["status"] == "wrf_namelist_generation_error"
    assert result["errors"][0]["code"] == "TIME_STEP_TOO_LARGE"


def test_validate_namelist_passes_and_registers_validation_artifact(tmp_root: Path):
    _create_case()
    generated = _loads(_handle_generate_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        artifact_id="wrf_namelist_case_001_v1",
    ))
    assert generated["status"] == "ready"

    result = _loads(_handle_validate_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        namelist_artifact_id="wrf_namelist_case_001_v1",
        validation_artifact_id="wrf_validation_case_001_v1",
    ))

    assert result["status"] == "passed"
    assert result["allowed_next_stage"] == "wrf-execution"
    artifact = ArtifactManager.get_artifact("proj", "case_001", "wrf_validation_case_001_v1")
    assert artifact is not None
    assert artifact.status == "passed"


def test_validate_namelist_fails_on_unresolved_placeholder(tmp_root: Path):
    _create_case()
    generated = _loads(_handle_generate_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        artifact_id="wrf_namelist_case_001_v1",
    ))
    assert generated["status"] == "ready"
    config_dir = Path(generated["config_dir"])
    (config_dir / "namelist.input").write_text("{{ unresolved }}", encoding="utf-8")

    result = _loads(_handle_validate_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        namelist_artifact_id="wrf_namelist_case_001_v1",
        validation_artifact_id="wrf_validation_case_001_v1",
    ))

    assert result["status"] == "failed"
    assert any(issue["code"] == "UNRESOLVED_TEMPLATE_PLACEHOLDER" for issue in result["errors"])
    assert result["allowed_next_stage"] is None


def test_run_wrf_requires_passed_validation(tmp_root: Path):
    _create_case()

    result = _loads(_handle_run_wrf.entrypoint(
        project_id="proj",
        case_id="case_001",
    ))

    assert result["status"] == "blocked"
    assert result["error_type"] == "validation_not_passed"


def test_run_wrf_prepares_manifest_and_job_after_validation(tmp_root: Path):
    _create_case()
    _handle_generate_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        artifact_id="wrf_namelist_case_001_v1",
    )
    _handle_validate_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        namelist_artifact_id="wrf_namelist_case_001_v1",
        validation_artifact_id="wrf_validation_case_001_v1",
    )

    result = _loads(_handle_run_wrf.entrypoint(
        project_id="proj",
        case_id="case_001",
        namelist_artifact_id="wrf_namelist_case_001_v1",
        validation_artifact_id="wrf_validation_case_001_v1",
        run_id="wrf_run_001",
    ))

    assert result["status"] == "prepared"
    assert result["run_id"] == "wrf_run_001"
    assert Path(result["run_manifest"]["path"]).is_file()
    job = JobManager.get_job("proj", "case_001", "job_wrf_wrf_run_001")
    assert job is not None
    assert job.status == "pending"
    assert job.remote_ref is not None
    assert "/projects/proj/cases/case_001/wrf/runs/wrf_run_001" in job.remote_ref.remote_dir


def test_wrf_group_uses_new_control_tools():
    names = get_tool_names_for_groups(["wrf"])

    assert "generate_namelist" in names
    assert "validate_namelist" in names
    assert "run_wrf" in names
    assert "validate_namelist_config" not in names
    assert "check_wrf_job" not in names
