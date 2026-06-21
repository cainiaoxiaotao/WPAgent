"""PALM control capability tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.tools import get_tool_names_for_groups
from agent.tools.control_tools import _handle_create_case
from agent.tools.palm_control_tools import (
    _handle_check_palm_job,
    _handle_collect_palm_outputs,
    _handle_diagnose_palm_failure,
    _handle_generate_palm_drivers,
    _handle_generate_palm_namelist,
    _handle_prepare_palm_retry,
    _handle_run_palm,
    _handle_validate_palm_namelist,
    _handle_validate_palm_output,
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
        "time_range": {"start": "2024-07-10 00:00:00 +08", "end": "2024-07-10 01:00:00 +08"},
    }
    result = _loads(_handle_create_case.entrypoint(
        project_id="proj",
        case_id="case_001",
        metadata_json=json.dumps(metadata),
    ))
    assert result["status"] == "ok"


def test_generate_palm_drivers_registers_bundle_and_children(tmp_root: Path):
    _create_case()

    result = _loads(_handle_generate_palm_drivers.entrypoint(
        project_id="proj",
        case_id="case_001",
        artifact_id="palm_drivers_v1",
    ))

    assert result["status"] == "ready"
    assert result["backend"] == "palmpy_wrf4palm"
    assert ArtifactManager.get_artifact("proj", "case_001", "palm_drivers_v1") is not None
    assert ArtifactManager.get_artifact("proj", "case_001", "palm_drivers_v1_static_driver") is not None
    assert ArtifactManager.get_artifact("proj", "case_001", "palm_drivers_v1_dynamic_driver") is not None


def test_validate_palm_namelist_requires_drivers(tmp_root: Path):
    _create_case()
    generated = _loads(_handle_generate_palm_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        artifact_id="palm_namelist_v1",
    ))
    assert generated["status"] == "ready"

    result = _loads(_handle_validate_palm_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        namelist_artifact_id="palm_namelist_v1",
        validation_artifact_id="palm_validation_v1",
    ))

    assert result["status"] == "failed"
    assert any(error["code"] == "PALM_DRIVER_BUNDLE_MISSING" for error in result["errors"])


def _prepare_validated_palm_run() -> Path:
    _create_case()
    _handle_generate_palm_drivers.entrypoint(
        project_id="proj",
        case_id="case_001",
        artifact_id="palm_drivers_v1",
    )
    _handle_generate_palm_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        artifact_id="palm_namelist_v1",
    )
    validation = _loads(_handle_validate_palm_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        namelist_artifact_id="palm_namelist_v1",
        validation_artifact_id="palm_validation_v1",
    ))
    assert validation["status"] == "passed"
    run = _loads(_handle_run_palm.entrypoint(
        project_id="proj",
        case_id="case_001",
        namelist_artifact_id="palm_namelist_v1",
        validation_artifact_id="palm_validation_v1",
        run_id="palm_run_001",
    ))
    assert run["status"] == "prepared"
    run_dir = StateManager._resolve("proj", "cases", "case_001", "palm", "runs", "palm_run_001")
    (run_dir / "palm_3d.nc").write_text("fake palm output", encoding="utf-8")
    (run_dir / "palm.log").write_text("PALM finished", encoding="utf-8")
    JobManager.update_job_status("proj", "case_001", "job_palm_palm_run_001", "completed")
    return run_dir


def test_palm_execution_monitoring_collection_validation(tmp_root: Path):
    _prepare_validated_palm_run()

    monitored = _loads(_handle_check_palm_job.entrypoint(
        project_id="proj",
        case_id="case_001",
        job_id="job_palm_palm_run_001",
    ))
    assert monitored["status"] == "completed"

    collected = _loads(_handle_collect_palm_outputs.entrypoint(
        project_id="proj",
        case_id="case_001",
        job_id="job_palm_palm_run_001",
        session_id="session_001",
    ))
    assert collected["status"] == "ready"
    assert Path(collected["collection_report"]).is_file()
    assert Path(collected["readme"]).is_file()

    validated = _loads(_handle_validate_palm_output.entrypoint(
        project_id="proj",
        case_id="case_001",
        output_artifact_ids_json=json.dumps([collected["artifacts"][0]["artifact_id"]]),
        validation_artifact_id="palm_output_validation_v1",
    ))
    assert validated["status"] == "passed"
    assert validated["next_stage"] == "visualization-and-reporting"


def test_palm_diagnosis_and_retry(tmp_root: Path):
    _create_case()
    _handle_generate_palm_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        artifact_id="palm_namelist_v1",
    )
    _handle_validate_palm_namelist.entrypoint(
        project_id="proj",
        case_id="case_001",
        namelist_artifact_id="palm_namelist_v1",
        validation_artifact_id="palm_validation_v1",
    )

    diagnosed = _loads(_handle_diagnose_palm_failure.entrypoint(
        project_id="proj",
        case_id="case_001",
        failure_source="palm-namelist-validation",
        diagnosis_artifact_id="palm_diagnosis_v1",
    ))
    assert diagnosed["status"] == "diagnosed"
    assert diagnosed["next_stage"] == "palm-retry-management"
    registry = StateManager.read_jsonl("proj", "diagnosis", "palm", "issue_resolution_registry.jsonl")
    assert registry

    retry = _loads(_handle_prepare_palm_retry.entrypoint(
        project_id="proj",
        case_id="case_001",
        diagnosis_artifact_id="palm_diagnosis_v1",
        retry_id="palm_retry_001",
    ))
    assert retry["status"] == "retry_planned"
    assert retry["retry_from_stage"] == "palm-driver-generation"
    artifact = ArtifactManager.get_artifact("proj", "case_001", "palm_retry_001")
    assert artifact is not None


def test_palm_group_uses_new_control_tools():
    names = set(get_tool_names_for_groups(["palm"]))

    assert "generate_palm_drivers" in names
    assert "generate_palm_namelist" in names
    assert "validate_palm_namelist" in names
    assert "run_palm" in names
    assert "check_palm_job" in names
    assert "collect_palm_outputs" in names
    assert "validate_palm_output" in names
    assert "diagnose_palm_failure" in names
    assert "prepare_palm_retry" in names
    assert "run_palmpy" not in names
    assert "run_wrf4palm" not in names
    assert "download_palm_trial" not in names
