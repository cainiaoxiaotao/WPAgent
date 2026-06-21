"""高层 plan_control 工具测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.common.state import StateManager
from agent.tools import get_tool_names_for_groups
from agent.tools.plan_control_tools import (
    _handle_create_plan,
    _handle_get_active_plan,
    _handle_list_plans,
    _handle_reflect_on_plan,
    _handle_update_plan_status,
    _handle_update_plan_step,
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


def test_create_plan_from_wrf_to_palm_template(tmp_root: Path):
    result = _loads(_handle_create_plan.entrypoint(
        project_id="proj",
        case_id="case_001",
        plan_id="plan_001",
        template="wrf_to_palm",
        description="WRF drives PALM",
    ))

    assert result["status"] == "ok"
    plan = result["plan"]
    assert plan["plan_id"] == "plan_001"
    assert plan["current_stage"] == "simulation-planning"
    assert plan["progress"]["total"] == 17
    driver_stage = next(
        stage for stage in plan["stages"]
        if stage["stage"] == "palm-driver-generation"
    )
    assert driver_stage["backend_chain"] == {
        "static_driver": "palmpy-workflow",
        "dynamic_driver": "wrf4palm-workflow",
    }


def test_create_plan_from_custom_stages_json(tmp_root: Path):
    result = _loads(_handle_create_plan.entrypoint(
        project_id="proj",
        case_id="case_001",
        plan_id="custom_plan",
        stages_json='[{"stage":"custom-stage","skill":"simulation-planning"}]',
    ))

    assert result["status"] == "ok"
    assert result["plan"]["stages"][0]["stage"] == "custom-stage"
    assert result["plan"]["stages"][0]["skill"] == "simulation-planning"


def test_update_plan_step_updates_current_stage(tmp_root: Path):
    _handle_create_plan.entrypoint(
        project_id="proj",
        case_id="case_001",
        plan_id="plan_001",
        template="wrf",
    )

    running = _loads(_handle_update_plan_step.entrypoint(
        project_id="proj",
        case_id="case_001",
        plan_id="plan_001",
        stage="simulation-planning",
        status="running",
    ))
    assert running["status"] == "ok"
    assert running["plan"]["current_stage"] == "simulation-planning"
    assert running["plan"]["stages"][0]["started_at"]

    completed = _loads(_handle_update_plan_step.entrypoint(
        project_id="proj",
        case_id="case_001",
        plan_id="plan_001",
        stage="simulation-planning",
        status="completed",
        note="done",
    ))
    assert completed["status"] == "ok"
    assert completed["plan"]["current_stage"] == "data-preparation"
    assert completed["plan"]["stages"][0]["completed_at"]
    assert completed["plan"]["stages"][0]["note"] == "done"


def test_update_plan_step_rejects_unknown_stage(tmp_root: Path):
    _handle_create_plan.entrypoint(
        project_id="proj",
        case_id="case_001",
        plan_id="plan_001",
        template="wrf",
    )

    result = _loads(_handle_update_plan_step.entrypoint(
        project_id="proj",
        case_id="case_001",
        plan_id="plan_001",
        stage="missing-stage",
        status="completed",
    ))

    assert result["status"] == "error"
    assert result["error_type"] == "StageNotFound"


def test_get_active_plan_and_list_plans(tmp_root: Path):
    _handle_create_plan.entrypoint(
        project_id="proj",
        case_id="case_001",
        plan_id="plan_001",
        template="data_preparation",
    )

    active = _loads(_handle_get_active_plan.entrypoint(
        project_id="proj",
        case_id="case_001",
    ))
    assert active["status"] == "ok"
    assert active["plan"]["plan_id"] == "plan_001"

    listed = _loads(_handle_list_plans.entrypoint(
        project_id="proj",
        case_id="case_001",
    ))
    assert listed["plan_ids"] == ["plan_001"]


def test_update_plan_status_and_reflect(tmp_root: Path):
    _handle_create_plan.entrypoint(
        project_id="proj",
        case_id="case_001",
        plan_id="plan_001",
        template="wrf_diagnosis",
    )
    _handle_update_plan_step.entrypoint(
        project_id="proj",
        case_id="case_001",
        plan_id="plan_001",
        stage="wrf-diagnosis-and-repair",
        status="failed",
        note="CFL instability",
    )
    updated = _loads(_handle_update_plan_status.entrypoint(
        project_id="proj",
        case_id="case_001",
        plan_id="plan_001",
        status="failed",
    ))
    assert updated["status"] == "ok"
    assert updated["plan"]["status"] == "failed"

    reflection = _loads(_handle_reflect_on_plan.entrypoint(
        project_id="proj",
        case_id="case_001",
        plan_id="plan_001",
    ))
    assert reflection["status"] == "ok"
    assert reflection["reflection"]["failed_stages"][0]["stage"] == "wrf-diagnosis-and-repair"
    assert "诊断修复" in reflection["reflection"]["advice"]


def test_plan_tool_group_replaces_legacy_planning_tools():
    names = set(get_tool_names_for_groups(["plan"]))

    assert {
        "create_plan",
        "get_plan",
        "list_plans",
        "get_active_plan",
        "update_plan_step",
        "update_plan_status",
        "reflect_on_plan",
    } <= names
    assert "decompose_task" not in names
    assert "get_plan_status" not in names
    assert "update_step_status" not in names
