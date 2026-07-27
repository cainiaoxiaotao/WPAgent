import json
from pathlib import Path

from agent.tools.wrf.tools import _handle_save_namelist_config
from agent.records.software_run_records import (
    bind_software_run_inputs,
    ensure_software_run,
)
from app.common.artifact import ArtifactManager
from app.common.config_version import ConfigVersionManager
from app.common.conversation import ConversationManager
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager


def _prepare_scope(tmp_path, monkeypatch):
    """创建保存 namelist 所需的最小生命周期对象。"""
    monkeypatch.setattr(StateManager, "_projects_root", tmp_path / "projects")
    project_id = "project_save_namelist"
    conversation_id = "conversation_save_namelist"
    simulation_case_id = "simulation_save_namelist"
    workflow_step_id = "step_save_namelist"
    ProjectManager.create_project(project_id)
    ConversationManager.create_conversation(project_id, conversation_id)
    SimulationCaseManager.create_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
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


def test_save_namelist_keeps_llm_text_and_generation_metadata(tmp_path, monkeypatch):
    """工具应原样保存 LLM 文本，不计算或改写 namelist 参数。"""
    scope = _prepare_scope(tmp_path, monkeypatch)
    wps_content = "&share\n max_dom = 2,\n/\n"
    wrf_content = "&domains\n max_dom = 2,\n dx = 9000, 3000,\n/\n"
    result = json.loads(_handle_save_namelist_config.entrypoint(
        project_id=scope[0],
        conversation_id=scope[1],
        simulation_case_id=scope[2],
        workflow_step_id=scope[3],
        wps_content=wps_content,
        wrf_content=wrf_content,
        generation_summary="9 km 到 3 km 的两层嵌套",
        reference_files=["skills/wrf-namelist-generation/templates/wrf/case.input"],
    ))

    assert result["status"] == "succeeded"
    assert Path(result["files"]["namelist_wps"]).read_text(encoding="utf-8") == wps_content
    assert Path(result["files"]["namelist_input"]).read_text(encoding="utf-8") == wrf_content

    wrf_version = ConfigVersionManager.get_config_version(
        scope[0],
        scope[1],
        scope[2],
        result["wrf_config_version_id"],
    )
    assert wrf_version is not None
    assert wrf_version.lifecycle_status == "draft"
    assert wrf_version.metadata["generation_method"] == "llm_full_text"
    assert wrf_version.metadata["generation_summary"] == "9 km 到 3 km 的两层嵌套"
    assert wrf_version.metadata["reference_files"] == [
        "skills/wrf-namelist-generation/templates/wrf/case.input"
    ]


def test_save_namelist_rejects_all_empty_content(tmp_path, monkeypatch):
    """两个配置都为空时不应创建 ConfigVersion 或 Artifact。"""
    scope = _prepare_scope(tmp_path, monkeypatch)
    result = json.loads(_handle_save_namelist_config.entrypoint(
        project_id=scope[0],
        conversation_id=scope[1],
        simulation_case_id=scope[2],
        workflow_step_id=scope[3],
        wps_content="",
        wrf_content="",
    ))

    assert result["status"] == "failed"
    assert "至少需要提供" in result["error"]


def test_save_namelist_supports_wps_only_stage(tmp_path, monkeypatch):
    """WPS 探测阶段可以只保存 namelist.wps。"""
    scope = _prepare_scope(tmp_path, monkeypatch)
    wps_content = "&share\n max_dom = 1,\n/\n"
    result = json.loads(_handle_save_namelist_config.entrypoint(
        project_id=scope[0],
        conversation_id=scope[1],
        simulation_case_id=scope[2],
        workflow_step_id=scope[3],
        wps_content=wps_content,
        wrf_content="",
    ))

    assert result["status"] == "succeeded"
    assert "wps_config_version_id" in result
    assert "wrf_config_version_id" not in result
    assert Path(result["files"]["namelist_wps"]).read_text(encoding="utf-8") == wps_content


def test_bind_software_run_inputs_uses_short_run_directory(tmp_path, monkeypatch):
    """SoftwareRun 输入快照应使用短路径，并同时包含 WPS 和 WRF 配置。"""
    project_id, conversation_id, simulation_case_id, workflow_step_id = _prepare_scope(
        tmp_path,
        monkeypatch,
    )
    result = json.loads(_handle_save_namelist_config.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        wps_content="&share\n max_dom = 1,\n/\n",
        wrf_content="&time_control\n run_hours = 3,\n/\n",
    ))

    validation_report = tmp_path / "validation.json"
    validation_report.write_text("{}", encoding="utf-8")
    validation_artifact = ArtifactManager.create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        "artifact_validation_report",
        name="validation",
        artifact_type="wrf_namelist_validation",
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_file", "path": str(validation_report)}],
    )
    for config_version_id in (
        result["wps_config_version_id"],
        result["wrf_config_version_id"],
    ):
        ConfigVersionManager.begin_validation(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
        )
        ConfigVersionManager.record_validation_result(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
            validation_artifact.artifact_id,
            passed=True,
        )
        ConfigVersionManager.activate_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
        )

    software_run = ensure_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "WRF",
    )
    _, config_dir = bind_software_run_inputs(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run.software_run_id,
        required_config_types=["wps_namelist", "wrf_namelist"],
    )

    staged_config_dir = Path(config_dir)
    assert staged_config_dir.parts[-4:] == (
        "runs",
        software_run.software_run_id,
        "inputs",
        "config",
    )
    assert "software_runs" not in staged_config_dir.parts
    assert (staged_config_dir / "namelist.wps").is_file()
    assert (staged_config_dir / "namelist.input").is_file()
