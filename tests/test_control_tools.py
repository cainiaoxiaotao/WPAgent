"""高层控制工具测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.common.state import StateManager
from agent.tools import get_tool_names_for_groups
from agent.tools.control_tools import (
    _handle_create_case,
    _handle_get_case_status,
    _handle_get_workflow_status,
    _handle_list_cases,
    _handle_register_artifact,
    _handle_update_case_status,
    _handle_verify_artifact,
)


@pytest.fixture
def tmp_root(tmp_path: Path) -> Path:
    root = tmp_path / "projects"
    root.mkdir()
    StateManager._projects_root = root
    yield root
    StateManager._projects_root = None


def _loads(raw: str) -> dict:
    return json.loads(raw)


def test_case_control_tools_create_list_and_update_case(tmp_root: Path):
    created = _loads(_handle_create_case.entrypoint(
        project_id="proj",
        case_id="case_001",
        metadata_json='{"target_area":"chengdu"}',
    ))

    assert created["status"] == "ok"
    assert created["case"]["project_id"] == "proj"
    assert created["case"]["case_id"] == "case_001"
    assert created["case"]["metadata"]["target_area"] == "chengdu"

    listed = _loads(_handle_list_cases.entrypoint(project_id="proj"))
    assert listed["case_ids"] == ["case_001"]

    updated = _loads(_handle_update_case_status.entrypoint(
        project_id="proj",
        case_id="case_001",
        status="running",
        metadata_json='{"stage":"wrf-execution"}',
    ))
    assert updated["status"] == "ok"
    assert updated["case"]["status"] == "running"
    assert updated["case"]["metadata"]["stage"] == "wrf-execution"


def test_artifact_control_tools_register_and_verify_inside_case_root(tmp_root: Path):
    _handle_create_case.entrypoint(project_id="proj", case_id="case_001")
    artifact_path = tmp_root / "proj" / "cases" / "case_001" / "wrf" / "out.nc"
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.write_text("dummy", encoding="utf-8")

    registered = _loads(_handle_register_artifact.entrypoint(
        project_id="proj",
        case_id="case_001",
        artifact_id="wrfout_001",
        artifact_type="wrf_run_output",
        path=str(artifact_path),
        contract_version="wrf_output_contract_v1",
        provenance_json='{"source":"test"}',
    ))

    assert registered["status"] == "ok"
    assert registered["artifact"]["artifact_id"] == "wrfout_001"
    assert registered["artifact"]["provenance"]["source"] == "test"

    verified = _loads(_handle_verify_artifact.entrypoint(
        project_id="proj",
        case_id="case_001",
        artifact_id="wrfout_001",
    ))
    assert verified["status"] == "ok"
    assert verified["verification"]["verified"] is True
    assert verified["verification"]["size"] == 5


def test_artifact_control_tools_reject_path_outside_case_root(tmp_root: Path):
    _handle_create_case.entrypoint(project_id="proj", case_id="case_001")
    outside_path = tmp_root / "outside.nc"
    outside_path.write_text("dummy", encoding="utf-8")

    _handle_register_artifact.entrypoint(
        project_id="proj",
        case_id="case_001",
        artifact_id="bad_artifact",
        artifact_type="wrf_run_output",
        path=str(outside_path),
    )
    verified = _loads(_handle_verify_artifact.entrypoint(
        project_id="proj",
        case_id="case_001",
        artifact_id="bad_artifact",
    ))

    assert verified["verification"]["verified"] is False
    assert verified["verification"]["reason"] == "artifact_path_outside_case_root"


def test_simulation_status_tools_return_case_summary(tmp_root: Path):
    _handle_create_case.entrypoint(project_id="proj", case_id="case_001")
    _handle_update_case_status.entrypoint(
        project_id="proj",
        case_id="case_001",
        status="running",
    )

    status = _loads(_handle_get_case_status.entrypoint(
        project_id="proj",
        case_id="case_001",
    ))
    assert status["status"] == "ok"
    assert status["case"]["status"] == "running"
    assert status["artifact_count"] == 0
    assert status["job_count"] == 0
    assert status["event_count"] >= 2

    workflow = _loads(_handle_get_workflow_status.entrypoint(
        project_id="proj",
        case_id="case_001",
    ))
    assert workflow["status"] == "ok"
    assert workflow["case_status"] == "running"
    assert workflow["stage_statuses"] == []


def test_control_tools_reject_unsafe_ids(tmp_root: Path):
    result = _loads(_handle_create_case.entrypoint(
        project_id="../evil",
        case_id="case_001",
    ))

    assert result["status"] == "error"
    assert result["error_type"] == "ValueError"


def test_control_tool_groups_are_registered():
    case_names = set(get_tool_names_for_groups(["case"]))
    artifact_names = set(get_tool_names_for_groups(["artifact"]))
    status_names = set(get_tool_names_for_groups(["simulation_status"]))

    assert {
        "create_case",
        "get_case_info",
        "list_cases",
        "set_active_case",
        "get_active_case",
        "update_case_status",
    } <= case_names
    assert {"register_artifact", "get_artifact", "list_artifacts", "verify_artifact"} <= artifact_names
    assert {"get_case_status", "get_workflow_status"} <= status_names
