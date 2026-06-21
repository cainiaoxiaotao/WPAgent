"""Visualization/reporting and experience extraction tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.tools import get_tool_names_for_groups
from agent.tools.control_tools import _handle_create_case
from agent.tools.experience_control_tools import _handle_extract_experience_candidates
from agent.tools.report_control_tools import _handle_generate_simulation_report
from app.common.artifact import ArtifactManager
from app.common.models import Artifact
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


def _create_case_with_validated_output() -> str:
    _handle_create_case.entrypoint(
        project_id="proj",
        case_id="case_001",
        metadata_json=json.dumps({
            "target_area": {"name": "成都中心城区"},
            "target_time": {"start": "2024-07-10T00:00:00", "end": "2024-07-10T01:00:00"},
        }),
    )
    output_path = StateManager._resolve("proj", "cases", "case_001", "palm", "runs", "palm_run_001", "outputs", "palm_3d.nc")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("fake output", encoding="utf-8")
    ArtifactManager.register_artifact("proj", "case_001", Artifact(
        artifact_id="palm_output_001",
        artifact_type="palm_output",
        case_id="case_001",
        project_id="proj",
        path=str(output_path),
        status="available",
    ))
    validation_path = StateManager._resolve("proj", "cases", "case_001", "palm", "validation", "palm_output_validation_v1.json")
    validation_path.parent.mkdir(parents=True, exist_ok=True)
    validation_path.write_text(json.dumps({"status": "passed"}), encoding="utf-8")
    ArtifactManager.register_artifact("proj", "case_001", Artifact(
        artifact_id="palm_output_validation_v1",
        artifact_type="palm_output_validation",
        case_id="case_001",
        project_id="proj",
        path=str(validation_path),
        status="passed",
    ))
    return "palm_output_001"


def test_generate_simulation_report_registers_report_artifact(tmp_root: Path):
    output_id = _create_case_with_validated_output()

    result = _loads(_handle_generate_simulation_report.entrypoint(
        project_id="proj",
        case_id="case_001",
        output_artifact_ids_json=json.dumps([output_id]),
        report_id="simulation_report_v1",
    ))

    assert result["status"] == "ready"
    assert result["next_stage"] == "experience-and-evolution"
    assert result["analysis_scope"]["area_basis"] == "target_area"
    assert Path(result["report_path"]).is_file()
    artifact = ArtifactManager.get_artifact("proj", "case_001", "simulation_report_v1")
    assert artifact is not None
    assert artifact.artifact_type == "visualization_report"


def test_extract_experience_candidates_uses_report_and_issue_registry(tmp_root: Path):
    output_id = _create_case_with_validated_output()
    _handle_generate_simulation_report.entrypoint(
        project_id="proj",
        case_id="case_001",
        output_artifact_ids_json=json.dumps([output_id]),
        report_id="simulation_report_v1",
    )
    StateManager.append_jsonl({
        "issue_id": "wrf_issue_001",
        "scope": "wrf",
        "status": "candidate",
        "applies_to_stages": ["wrf-namelist-generation"],
        "evidence_artifacts": ["wrf_diagnosis_v1"],
    }, "proj", "diagnosis", "wrf", "issue_resolution_registry.jsonl")

    result = _loads(_handle_extract_experience_candidates.entrypoint(
        project_id="proj",
        case_id="case_001",
        extraction_id="experience_v1",
    ))

    assert result["status"] == "candidates_created"
    assert result["auto_published"] is False
    assert len(result["candidates"]) >= 2
    artifact = ArtifactManager.get_artifact("proj", "case_001", "experience_v1")
    assert artifact is not None
    assert artifact.artifact_type == "experience_extraction"


def test_reporting_and_experience_tool_groups_registered():
    plot_names = set(get_tool_names_for_groups(["plot"]))
    evolution_names = set(get_tool_names_for_groups(["evolution"]))

    assert "generate_simulation_report" in plot_names
    assert "extract_experience_candidates" in evolution_names
    assert "list_evolution_candidates" in evolution_names
