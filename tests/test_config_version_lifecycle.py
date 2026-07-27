"""ConfigVersion 生命周期与不可变快照规则测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.tools.wrf.tools import (
    _handle_save_namelist_config,
    _handle_validate_namelist_config,
)
from agent.tools.palm.tools import (
    _handle_generate_palm_namelist,
    _handle_generate_palmpy_config,
    _handle_generate_wrf4palm_config,
    _handle_validate_palm_config,
)
from app.common.artifact import ArtifactManager
from app.common.config_version import ConfigVersionManager
from app.common.conversation import ConversationManager
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager


_VALID_WPS = """&share
 max_dom = 1,
 start_date = '2026-05-22_12:00:00',
 end_date = '2026-05-22_15:00:00',
 interval_seconds = 3600,
/
&geogrid
 parent_id = 1,
 parent_grid_ratio = 1,
 i_parent_start = 1,
 j_parent_start = 1,
 e_we = 100,
 e_sn = 100,
 dx = 9000,
 dy = 9000,
/
&ungrib
 out_format = 'WPS',
 prefix = 'FILE',
/
&metgrid
 fg_name = 'FILE',
/
"""

_VALID_WRF = """&time_control
 run_days = 0,
 run_hours = 3,
 interval_seconds = 3600,
 start_year = 2026,
 start_month = 5,
 start_day = 22,
 start_hour = 12,
 end_year = 2026,
 end_month = 5,
 end_day = 22,
 end_hour = 15,
/
&domains
 max_dom = 1,
 time_step = 45,
 e_we = 100,
 e_sn = 100,
 dx = 9000,
 dy = 9000,
 parent_id = 1,
 parent_grid_ratio = 1,
 i_parent_start = 1,
 j_parent_start = 1,
/
&physics
 mp_physics = 8,
 cu_physics = 1,
 ra_lw_physics = 4,
 ra_sw_physics = 4,
 bl_pbl_physics = 1,
 sf_sfclay_physics = 1,
 sf_surface_physics = 2,
/
&dynamics
 hybrid_opt = 1,
/
&bdy_control
 specified = .true.,
 nested = .false.,
/
&namelist_quilt
 nio_tasks_per_group = 0,
 nio_groups = 1,
/
"""


_DISPLACED_NESTED_WPS = """&share
 max_dom = 2,
 start_date = '2026-05-22_12:00:00','2026-05-22_12:00:00',
 end_date = '2026-05-22_15:00:00','2026-05-22_15:00:00',
 interval_seconds = 3600,
/
&geogrid
 parent_id = 1, 1,
 parent_grid_ratio = 1, 3,
 i_parent_start = 1, 13,
 j_parent_start = 1, 13,
 e_we = 109, 61,
 e_sn = 109, 61,
 dx = 27000,
 dy = 27000,
 map_proj = 'lambert',
 ref_lat = 30.54,
 ref_lon = 104.31,
 truelat1 = 30.0,
 truelat2 = 60.0,
 stand_lon = 104.31,
/
&ungrib
 out_format = 'WPS',
 prefix = 'FILE',
/
&metgrid
 fg_name = 'FILE',
/
"""


def _prepare_scope(tmp_path, monkeypatch) -> tuple[str, str, str, str]:
    """创建 ConfigVersion 所需的最小生命周期归属对象。"""
    monkeypatch.setattr(StateManager, "_projects_root", tmp_path / "projects")
    project_id = "project_config"
    conversation_id = "conversation_config"
    simulation_case_id = "simulation_config"
    workflow_step_id = "step_config"
    ProjectManager.create_project(project_id, name="配置版本测试")
    ConversationManager.create_conversation(project_id, conversation_id, title="测试对话")
    SimulationCaseManager.create_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
        title="测试案例",
        objective="验证配置版本",
    )
    WorkflowStepManager.create_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        order_index=1,
        title="配置生成",
    )
    return project_id, conversation_id, simulation_case_id, workflow_step_id


def _create_artifact(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    artifact_id: str,
    artifact_type: str,
):
    """登记一个可被 ConfigVersion 引用的测试 Artifact。"""
    return ArtifactManager.create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact_id,
        name=artifact_id,
        artifact_type=artifact_type,
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_file", "path": f"C:/tmp/{artifact_id}"}],
    )


def test_config_version_is_immutable_and_tracks_validation_and_activation(
    tmp_path,
    monkeypatch,
):
    """配置修改创建子版本，校验和激活都保留完整历史。"""
    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    parent_artifact = _create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "artifact_wps_parent",
        "wps_namelist",
    )
    parent = ConfigVersionManager.create_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "cfg_wps_parent",
        config_type="wps_namelist",
        config_artifact_ids=[parent_artifact.artifact_id],
    )
    assert parent.lifecycle_status == "draft"
    assert parent.parent_config_version_id is None

    with pytest.raises(ValueError, match="不可变字段"):
        ConfigVersionManager.update_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            parent.config_version_id,
            {"config_artifact_ids": []},
        )

    ConfigVersionManager.begin_validation(
        project_id,
        conversation_id,
        simulation_case_id,
        parent.config_version_id,
    )
    parent_validation = _create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "artifact_wps_parent_validation",
        "config_validation",
    )
    validated_parent = ConfigVersionManager.record_validation_result(
        project_id,
        conversation_id,
        simulation_case_id,
        parent.config_version_id,
        parent_validation.artifact_id,
        passed=True,
    )
    assert validated_parent is not None
    assert validated_parent.lifecycle_status == "validated"
    assert validated_parent.validation_artifact_ids == [parent_validation.artifact_id]

    active_parent = ConfigVersionManager.activate_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        parent.config_version_id,
    )
    assert active_parent is not None
    assert active_parent.lifecycle_status == "active"

    child_artifact = _create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "artifact_wps_child",
        "wps_namelist",
    )
    child = ConfigVersionManager.create_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "cfg_wps_child",
        config_type="wps_namelist",
        parent_config_version_id=parent.config_version_id,
        config_artifact_ids=[child_artifact.artifact_id],
    )
    assert child.parent_config_version_id == parent.config_version_id

    ConfigVersionManager.begin_validation(
        project_id,
        conversation_id,
        simulation_case_id,
        child.config_version_id,
    )
    child_validation = _create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "artifact_wps_child_validation",
        "config_validation",
    )
    ConfigVersionManager.record_validation_result(
        project_id,
        conversation_id,
        simulation_case_id,
        child.config_version_id,
        child_validation.artifact_id,
        passed=True,
    )
    active_child = ConfigVersionManager.activate_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        child.config_version_id,
    )
    refreshed_parent = ConfigVersionManager.get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        parent.config_version_id,
    )
    assert active_child is not None
    assert active_child.lifecycle_status == "active"
    assert refreshed_parent is not None
    assert refreshed_parent.lifecycle_status == "superseded"


def test_config_version_rejects_mismatched_parent_and_config_artifact(
    tmp_path,
    monkeypatch,
):
    """父版本类型和配置 Artifact 类型都必须与 ConfigVersion 类型一致。"""
    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    wrf_artifact = _create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "artifact_wrf",
        "wrf_namelist",
    )
    parent = ConfigVersionManager.create_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "cfg_wrf_parent",
        config_type="wrf_namelist",
        config_artifact_ids=[wrf_artifact.artifact_id],
    )

    palm_artifact = _create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "artifact_palm",
        "palm_namelist",
    )

    with pytest.raises(ValueError, match="config_type 必须一致"):
        ConfigVersionManager.create_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
            "cfg_palm_child",
            config_type="palm_namelist",
            parent_config_version_id=parent.config_version_id,
            config_artifact_ids=[palm_artifact.artifact_id],
        )

    with pytest.raises(ValueError, match="只能关联 artifact_type"):
        ConfigVersionManager.create_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
            "cfg_wps_invalid",
            config_type="wps_namelist",
            config_artifact_ids=[wrf_artifact.artifact_id],
        )


def test_save_namelist_creates_independent_wps_and_wrf_versions(
    tmp_path,
    monkeypatch,
):
    """一次 WRF namelist 生成必须创建两个独立的 ConfigVersion。"""
    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    params = {
        "max_dom": 1,
        "start_year": [2025],
        "start_month": [1],
        "start_day": [8],
        "start_hour": [0],
        "end_year": [2025],
        "end_month": [1],
        "end_day": [8],
        "end_hour": [3],
        "dx": [9000],
        "dy": [9000],
        "e_we": [61],
        "e_sn": [61],
        "parent_grid_ratio": [1],
    }
    result = json.loads(_handle_save_namelist_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        wps_content="&share\n max_dom = 1,\n/\n",
        wrf_content="&domains\n max_dom = 1,\n time_step = 45,\n/\n",
    ))

    assert result["status"] == "succeeded"
    assert result["wps_config_version_id"]
    assert result["wrf_config_version_id"]
    wps_version = ConfigVersionManager.get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        result["wps_config_version_id"],
    )
    wrf_version = ConfigVersionManager.get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        result["wrf_config_version_id"],
    )
    assert wps_version is not None
    assert wrf_version is not None
    assert wps_version.config_type == "wps_namelist"
    assert wrf_version.config_type == "wrf_namelist"
    assert len(wps_version.config_artifact_ids) == 1
    assert len(wrf_version.config_artifact_ids) == 1
    wps_artifact = ArtifactManager.get_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        wps_version.config_artifact_ids[0],
    )
    wrf_artifact = ArtifactManager.get_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        wrf_version.config_artifact_ids[0],
    )
    assert wps_artifact is not None
    assert wrf_artifact is not None
    wps_path = Path(wps_artifact.locations[0]["path"])
    wrf_path = Path(wrf_artifact.locations[0]["path"])
    assert wps_artifact.locations[0]["kind"] == "local_file"
    assert wrf_artifact.locations[0]["kind"] == "local_file"
    assert wps_path.parent.name == wps_version.config_version_id
    assert wrf_path.parent.name == wrf_version.config_version_id
    assert wps_path.parent.parent.name == "configs"
    assert wrf_path.parent.parent.name == "configs"
    assert wps_path.name == "namelist.wps"
    assert wrf_path.name == "namelist.input"
    assert not (
        StateManager._resolve(
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
            simulation_case_id,
        )
        / "namelist.input"
    ).exists()

    validation = json.loads(_handle_validate_namelist_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        wps_config_version_id=wps_version.config_version_id,
        wrf_config_version_id=wrf_version.config_version_id,
    ))
    assert validation["status"] in {"succeeded", "failed"}
    assert validation["validation_artifact_id"]
    validated_wps = ConfigVersionManager.get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        wps_version.config_version_id,
    )
    validated_wrf = ConfigVersionManager.get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        wrf_version.config_version_id,
    )
    assert validated_wps is not None
    assert validated_wrf is not None
    expected_status = "active" if validation["status"] == "succeeded" else "rejected"
    assert validated_wps.lifecycle_status == expected_status
    assert validated_wrf.lifecycle_status == expected_status
    assert validated_wps.validation_artifact_ids == [validation["validation_artifact_id"]]
    assert validated_wrf.validation_artifact_ids == [validation["validation_artifact_id"]]


def test_validate_active_wps_with_draft_wrf_activates_wrf(
    tmp_path,
    monkeypatch,
):
    """active WPS 可与新的 draft WRF 成对校验，并自动激活 WRF。"""
    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    wps_result = json.loads(_handle_save_namelist_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        wps_content=_VALID_WPS,
        wrf_content="",
    ))
    first_validation = json.loads(_handle_validate_namelist_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        wps_config_version_id=wps_result["wps_config_version_id"],
        wrf_config_version_id="",
    ))
    assert first_validation["status"] == "succeeded"

    wrf_result = json.loads(_handle_save_namelist_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        wps_content="",
        wrf_content=_VALID_WRF,
    ))
    pair_validation = json.loads(_handle_validate_namelist_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        wps_config_version_id=wps_result["wps_config_version_id"],
        wrf_config_version_id=wrf_result["wrf_config_version_id"],
    ))

    assert pair_validation["status"] == "succeeded"
    wps_version = ConfigVersionManager.get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        wps_result["wps_config_version_id"],
    )
    wrf_version = ConfigVersionManager.get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        wrf_result["wrf_config_version_id"],
    )
    assert wps_version is not None
    assert wrf_version is not None
    assert wps_version.lifecycle_status == "active"
    assert wrf_version.lifecycle_status == "active"


def test_domain_geometry_failure_rejects_config_version(tmp_path, monkeypatch):
    """目标 domain 位置错误时，validation Artifact 必须驱动 ConfigVersion 拒绝。"""
    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    SimulationCaseManager.update_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
        {
            "metadata": {
                "domain_requirement": {
                    "target_domain": "d02",
                    "mode": "center",
                    "latitude": 30.54,
                    "longitude": 104.31,
                    "tolerance_km": 2,
                }
            }
        },
    )
    saved = json.loads(_handle_save_namelist_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        wps_content=_DISPLACED_NESTED_WPS,
        wrf_content="",
    ))

    validation = json.loads(_handle_validate_namelist_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        wps_config_version_id=saved["wps_config_version_id"],
        wrf_config_version_id="",
    ))

    config_version = ConfigVersionManager.get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        saved["wps_config_version_id"],
    )
    assert validation["status"] == "failed"
    assert validation["domain_geometry"]["passed"] is False
    assert config_version is not None
    assert config_version.lifecycle_status == "rejected"


def test_save_namelist_preserves_previous_config_files(tmp_path, monkeypatch):
    """创建子版本时必须保留父版本文件及其原始内容。"""
    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    params = {
        "max_dom": 1,
        "start_year": [2025],
        "start_month": [1],
        "start_day": [8],
        "start_hour": [0],
        "end_year": [2025],
        "end_month": [1],
        "end_day": [8],
        "end_hour": [3],
        "dx": [9000],
        "dy": [9000],
        "e_we": [61],
        "e_sn": [61],
        "parent_grid_ratio": [1],
        "time_step": 45,
    }
    first = json.loads(_handle_save_namelist_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        wps_content="&share\n max_dom = 1,\n/\n",
        wrf_content="&domains\n max_dom = 1,\n time_step = 45,\n/\n",
    ))
    first_wps_path = Path(first["files"]["namelist_wps"])
    first_wrf_path = Path(first["files"]["namelist_input"])
    first_wps_content = first_wps_path.read_text(encoding="utf-8")
    first_wrf_content = first_wrf_path.read_text(encoding="utf-8")

    params["time_step"] = 30
    second = json.loads(_handle_save_namelist_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        parent_wps_config_version_id=first["wps_config_version_id"],
        parent_wrf_config_version_id=first["wrf_config_version_id"],
        wps_content="&share\n max_dom = 1,\n/\n",
        wrf_content="&domains\n max_dom = 1,\n time_step = 30,\n/\n",
    ))

    assert second["wps_config_version_id"] != first["wps_config_version_id"]
    assert second["wrf_config_version_id"] != first["wrf_config_version_id"]
    assert Path(second["files"]["namelist_wps"]).parent != first_wps_path.parent
    assert Path(second["files"]["namelist_input"]).parent != first_wrf_path.parent
    assert first_wps_path.read_text(encoding="utf-8") == first_wps_content
    assert first_wrf_path.read_text(encoding="utf-8") == first_wrf_content
    assert Path(second["files"]["namelist_input"]).read_text(encoding="utf-8") != first_wrf_content


def test_artifact_location_schema_and_local_verification(tmp_path, monkeypatch):
    """Artifact 只接受统一位置类型，并按文件或目录类型进行验证。"""
    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    local_file = tmp_path / "namelist.input"
    local_file.write_text("&time_control\n/\n", encoding="utf-8")
    artifact = ArtifactManager.create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        "artifact_verified_file",
        artifact_type="wrf_namelist",
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_file", "path": str(local_file)}],
    )
    verification = ArtifactManager.verify_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact.artifact_id,
    )
    assert verification["verified"] is True
    assert verification["locations"][0]["is_file"] is True

    with pytest.raises(ValueError, match="kind 不受支持"):
        ArtifactManager.create_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            "artifact_legacy_location",
            locations=[{"kind": "local_path", "path": str(local_file)}],
        )

    with pytest.raises(ValueError, match="artifact_id 已存在"):
        ArtifactManager.create_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact.artifact_id,
            locations=[{"kind": "local_file", "path": str(local_file)}],
        )


@pytest.mark.parametrize(
    ("handler", "expected_file", "config_type"),
    [
        (_handle_generate_palmpy_config, "palmpy.ini", "palmpy_config"),
        (_handle_generate_wrf4palm_config, "wrf4palm.ini", "wrf4palm_config"),
        (_handle_generate_palm_namelist, "palm_p3d", "palm_namelist"),
    ],
)
def test_palm_config_generators_use_version_directories(
    tmp_path,
    monkeypatch,
    handler,
    expected_file,
    config_type,
):
    """PALMPY、WRF4PALM 和 PALM 配置都必须写入自己的版本目录。"""
    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    params = {
        "palm_nx": 100,
        "palm_ny": 100,
        "palm_nz": 60,
        "palm_dx_m": 10,
        "palm_dy_m": 10,
        "center_lat": 30.57,
        "center_lon": 104.07,
        "wrf_output_path": "/remote/wrf_output",
            "origin_date_time": "2025-01-08 00:00:00 +00",
            "end_time": 3600,
            "dynamic_ts_seconds": 3600,
            "output_dt": 300,
    }
    if handler is _handle_generate_palmpy_config:
        params = {
            "palm_nx": 100,
            "palm_ny": 100,
            "palm_dx_m": 10,
            "palm_dy_m": 10,
            "center_lat": 30.57,
            "center_lon": 104.07,
            "end_time": 3600,
            "enable_terrain": False,
            "enable_landcover": False,
            "enable_buildings_2d": False,
            "enable_buildings_3d": False,
        }
    result = json.loads(handler.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        params_json=json.dumps(params),
    ))

    assert result["status"] == "succeeded"
    config_version = ConfigVersionManager.get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        result["config_version_id"],
    )
    assert config_version is not None
    assert config_version.config_type == config_type
    config_path = Path(result["config_dir"]) / expected_file
    assert config_path.is_file()
    assert config_path.parent.name == config_version.config_version_id
    assert config_path.parent.parent.name == "configs"


def test_palm_config_validation_registers_validation_artifact(tmp_path, monkeypatch):
    """PALM 配置文件的基础校验必须更新对应 ConfigVersion。"""
    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    config_path = Path(tmp_path) / "palm_p3d"
    config_path.write_text(
        """
&initialization_parameters
 nx = 49,
 ny = 49,
 nz = 20,
 dx = 10.0,
 dy = 10.0,
 dz = 10.0,
/
&runtime_parameters
 end_time = 3600.0,
/
""",
        encoding="utf-8",
    )
    artifact = ArtifactManager.create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        "artifact_palm_config",
        name="PALM namelist",
        artifact_type="palm_namelist",
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_file", "path": str(config_path)}],
    )
    config_version = ConfigVersionManager.create_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "cfg_palm_config",
        config_type="palm_namelist",
        config_artifact_ids=[artifact.artifact_id],
    )

    result = json.loads(_handle_validate_palm_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        config_version_id=config_version.config_version_id,
    ))

    assert result["status"] == "succeeded"
    assert result["activated"] is True
    updated = ConfigVersionManager.get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        config_version.config_version_id,
    )
    assert updated is not None
    assert updated.lifecycle_status == "active"
    assert updated.validation_artifact_ids == [result["validation_artifact_id"]]


def test_palmpy_config_derives_local_utm_and_grid_geometry(tmp_path, monkeypatch):
    """PALMPY projection and geometry must be derived instead of guessed."""
    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    params = {
        "palm_nx": 99,
        "palm_ny": 79,
        "palm_dx_m": 10,
        "palm_dy_m": 10,
        "center_lat": 39.90,
        "center_lon": 116.40,
        "end_time": 3600,
        "enable_terrain": False,
        "enable_landcover": False,
        "enable_buildings_2d": False,
        "enable_buildings_3d": False,
    }

    result = json.loads(_handle_generate_palmpy_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        params_json=json.dumps(params),
    ))

    assert result["status"] == "succeeded"
    projection = result["params_used"]["projection"]
    assert projection["epsg"] == 32650
    assert projection["width_m"] == 1000
    assert projection["height_m"] == 800
    content = (Path(result["config_dir"]) / "palmpy.ini").read_text(encoding="utf-8")
    assert "input_crs_epsg      = 32650" in content
    assert "xlen            = 1000" in content
    assert "ylen            = 800" in content


def test_palmpy_config_validation_checks_saved_spatial_contract(tmp_path, monkeypatch):
    """ConfigVersion validation must inspect the GIS file saved in its contract."""
    import numpy as np
    import rasterio
    from rasterio.transform import from_bounds

    from app.functions.provider_palm_prep import project_lonlat

    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    center_x, center_y = project_lonlat(104.31, 30.54, "EPSG:32648")
    terrain_path = tmp_path / "terrain_utm.tif"
    transform = from_bounds(
        center_x - 600,
        center_y - 600,
        center_x + 600,
        center_y + 600,
        width=120,
        height=120,
    )
    with rasterio.open(
        terrain_path,
        "w",
        driver="GTiff",
        width=120,
        height=120,
        count=1,
        dtype="float32",
        crs="EPSG:32648",
        transform=transform,
    ) as dataset:
        dataset.write(np.ones((120, 120), dtype=np.float32), 1)

    generated = json.loads(_handle_generate_palmpy_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        params_json=json.dumps({
            "palm_nx": 99,
            "palm_ny": 99,
            "palm_dx_m": 10,
            "palm_dy_m": 10,
            "center_lat": 30.54,
            "center_lon": 104.31,
            "end_time": 3600,
            "palmpy_dhm_local_path": str(terrain_path),
            "enable_terrain": True,
            "enable_landcover": False,
            "enable_buildings_2d": False,
            "enable_buildings_3d": False,
        }),
    ))
    assert generated["status"] == "succeeded"

    validated = json.loads(_handle_validate_palm_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        config_version_id=generated["config_version_id"],
    ))

    assert validated["status"] == "succeeded"
    assert validated["activated"] is True
    assert validated["spatial_validation"]["passed"] is True
    assert validated["spatial_validation"]["target_crs"] == "EPSG:32648"
    active = ConfigVersionManager.get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        generated["config_version_id"],
    )
    assert active is not None
    assert active.lifecycle_status == "active"


def test_palmpy_config_rejects_raw_ini_fields(tmp_path, monkeypatch):
    """PALMPY 生成工具不得静默接受 palmpy.ini 的原始字段。"""
    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    result = json.loads(_handle_generate_palmpy_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        params_json=json.dumps({
            "palm_nx": 99,
            "palm_ny": 99,
            "palm_dx_m": 10,
            "palm_dy_m": 10,
            "center_lat": 30.54,
            "center_lon": 104.31,
            "end_time": 3600,
            "casename": "must_not_be_accepted",
        }),
    ))

    assert result["status"] == "failed"
    assert result["unknown_fields"] == ["casename"]
    assert "accepted_fields" in result


def test_palmpy_config_requires_enabled_gis_file(tmp_path, monkeypatch):
    """启用 GIS 要素时必须绑定真实本地文件。"""
    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    result = json.loads(_handle_generate_palmpy_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        params_json=json.dumps({
            "palm_nx": 99,
            "palm_ny": 99,
            "palm_dx_m": 10,
            "palm_dy_m": 10,
            "center_lat": 30.54,
            "center_lon": 104.31,
            "end_time": 3600,
            "enable_terrain": True,
            "enable_landcover": False,
            "enable_buildings_2d": False,
            "enable_buildings_3d": False,
        }),
    ))

    assert result["status"] == "failed"
    assert "palmpy_dhm_local_path" in result["errors"][0]
