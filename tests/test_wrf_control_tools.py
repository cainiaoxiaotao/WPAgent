"""WRF control capability tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.tools import get_tool_names_for_groups
from agent.tools.control_tools import _handle_create_case
from agent.tools.wrf_control_tools import (
    _handle_check_wrf_job,
    _handle_collect_wrf_outputs,
    _handle_diagnose_wrf_failure,
    _handle_generate_namelist,
    _handle_prepare_wrf_retry,
    _handle_run_wrf,
    _handle_validate_namelist,
    _handle_validate_wrf_output,
)
from app.common.models import Artifact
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


def _prepare_completed_wrf_run() -> Path:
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
    _handle_run_wrf.entrypoint(
        project_id="proj",
        case_id="case_001",
        namelist_artifact_id="wrf_namelist_case_001_v1",
        validation_artifact_id="wrf_validation_case_001_v1",
        run_id="wrf_run_001",
    )
    run_dir = StateManager._resolve("proj", "cases", "case_001", "wrf", "runs", "wrf_run_001")
    (run_dir / "wrfout_d01_2024-07-10_00_00_00").write_text("fake wrfout", encoding="utf-8")
    (run_dir / "rsl.error.0000").write_text("SUCCESS COMPLETE WRF", encoding="utf-8")
    JobManager.update_job_status("proj", "case_001", "job_wrf_wrf_run_001", "completed")
    return run_dir


def test_check_wrf_job_registers_monitoring_artifact(tmp_root: Path):
    _prepare_completed_wrf_run()

    result = _loads(_handle_check_wrf_job.entrypoint(
        project_id="proj",
        case_id="case_001",
        job_id="job_wrf_wrf_run_001",
    ))

    assert result["status"] == "completed"
    assert result["next_stage"] == "wrf-output-collection"
    artifact = ArtifactManager.get_artifact(
        "proj",
        "case_001",
        result["monitoring_artifact"]["artifact_id"],
    )
    assert artifact is not None
    assert artifact.artifact_type == "wrf_job_monitoring"


def test_collect_wrf_outputs_registers_outputs_report_and_readme(tmp_root: Path):
    _prepare_completed_wrf_run()

    result = _loads(_handle_collect_wrf_outputs.entrypoint(
        project_id="proj",
        case_id="case_001",
        job_id="job_wrf_wrf_run_001",
        session_id="session_001",
    ))

    assert result["status"] == "ready"
    assert result["next_stage"] == "wrf-output-validation"
    assert Path(result["collection_report"]).is_file()
    assert Path(result["readme"]).is_file()
    assert result["remote_cleanup"]["requested"] is True
    wrfout_artifacts = ArtifactManager.list_artifacts("proj", "case_001", "wrfout")
    assert len(wrfout_artifacts) == 1
    assert Path(wrfout_artifacts[0].path).is_file()


def test_validate_wrf_output_requires_l3_reference_data(tmp_root: Path):
    _prepare_completed_wrf_run()
    collected = _loads(_handle_collect_wrf_outputs.entrypoint(
        project_id="proj",
        case_id="case_001",
        job_id="job_wrf_wrf_run_001",
    ))
    wrfout_id = collected["artifacts"][0]["artifact_id"]

    result = _loads(_handle_validate_wrf_output.entrypoint(
        project_id="proj",
        case_id="case_001",
        wrfout_artifact_ids_json=json.dumps([wrfout_id]),
        validation_artifact_id="wrf_output_validation_v1",
    ))

    assert result["status"] == "needs_reference_data"
    assert result["failed_level"] == "L3"
    assert result["recommended_next_stage"] == "data-preparation"


def test_validate_wrf_output_passes_with_reference_artifact(tmp_root: Path):
    _prepare_completed_wrf_run()
    collected = _loads(_handle_collect_wrf_outputs.entrypoint(
        project_id="proj",
        case_id="case_001",
        job_id="job_wrf_wrf_run_001",
    ))
    wrfout_id = collected["artifacts"][0]["artifact_id"]
    ref_path = StateManager._resolve("proj", "cases", "case_001", "validation", "era5_ref.txt")
    ref_path.parent.mkdir(parents=True, exist_ok=True)
    ref_path.write_text("reference", encoding="utf-8")
    ArtifactManager.register_artifact("proj", "case_001", Artifact(
        artifact_id="era5_surface_v1",
        artifact_type="era5_surface",
        case_id="case_001",
        project_id="proj",
        path=str(ref_path),
        status="available",
    ))

    result = _loads(_handle_validate_wrf_output.entrypoint(
        project_id="proj",
        case_id="case_001",
        wrfout_artifact_ids_json=json.dumps([wrfout_id]),
        reference_artifact_ids_json=json.dumps(["era5_surface_v1"]),
        validation_artifact_id="wrf_output_validation_v1",
    ))

    assert result["status"] == "passed"
    assert result["next_stage"] == "palm-driver-generation"
    assert result["validation_levels"]["l1"]["status"] == "passed"
    assert result["validation_levels"]["l2"]["plausibility"] == "plausible"
    assert result["validation_levels"]["l3"]["status"] == "passed"


def test_diagnose_wrf_failure_writes_artifact_and_issue_registry(tmp_root: Path):
    _prepare_completed_wrf_run()
    collected = _loads(_handle_collect_wrf_outputs.entrypoint(
        project_id="proj",
        case_id="case_001",
        job_id="job_wrf_wrf_run_001",
    ))
    _handle_validate_wrf_output.entrypoint(
        project_id="proj",
        case_id="case_001",
        wrfout_artifact_ids_json=json.dumps([collected["artifacts"][0]["artifact_id"]]),
        validation_artifact_id="wrf_output_validation_v1",
    )

    result = _loads(_handle_diagnose_wrf_failure.entrypoint(
        project_id="proj",
        case_id="case_001",
        failure_source="wrf-output-validation",
        diagnosis_artifact_id="wrf_diagnosis_v1",
    ))

    assert result["status"] == "diagnosed"
    assert result["next_stage"] == "wrf-retry-management"
    assert result["diagnosis"]["failure_type"] == "missing_or_failed_cross_validation"
    artifact = ArtifactManager.get_artifact("proj", "case_001", "wrf_diagnosis_v1")
    assert artifact is not None
    registry = StateManager.read_jsonl("proj", "diagnosis", "wrf", "issue_resolution_registry.jsonl")
    assert registry
    assert registry[-1]["status"] == "candidate"


def test_prepare_wrf_retry_creates_retry_plan_with_boundaries(tmp_root: Path):
    _prepare_completed_wrf_run()
    _handle_diagnose_wrf_failure.entrypoint(
        project_id="proj",
        case_id="case_001",
        failure_source="wrf-output-validation",
        error_summary_json=json.dumps({"failed_level": "L3", "message": "missing reference"}),
        diagnosis_artifact_id="wrf_diagnosis_v1",
    )

    result = _loads(_handle_prepare_wrf_retry.entrypoint(
        project_id="proj",
        case_id="case_001",
        diagnosis_artifact_id="wrf_diagnosis_v1",
        retry_id="wrf_retry_001",
    ))

    assert result["status"] == "retry_planned"
    assert result["next_stage"] == "data-preparation"
    artifact = ArtifactManager.get_artifact("proj", "case_001", "wrf_retry_001")
    assert artifact is not None
    plan = json.loads(Path(artifact.path).read_text(encoding="utf-8"))
    assert plan["boundary_policy"]["cannot_change_project_id"] is True
    assert plan["boundary_policy"]["palm_scope_excluded"] is True


def test_wrf_group_uses_new_control_tools():
    names = get_tool_names_for_groups(["wrf"])

    assert "generate_namelist" in names
    assert "validate_namelist" in names
    assert "run_wrf" in names
    assert "check_wrf_job" in names
    assert "collect_wrf_outputs" in names
    assert "validate_wrf_output" in names
    assert "diagnose_wrf_failure" in names
    assert "prepare_wrf_retry" in names
    assert "validate_namelist_config" not in names
    assert "download_trial" not in names
    assert "validate_wrf" not in names
