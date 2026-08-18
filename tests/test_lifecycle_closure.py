"""跨模型生命周期闭环测试。"""

from __future__ import annotations

import json
from pathlib import Path
import zipfile

import pytest

from agent.records.download_records import create_download_run, sync_download_run_from_service
from agent.records.software_run_records import (
    bind_software_run_inputs,
    ensure_software_run,
    register_software_run_external_ref,
    register_software_run_log_artifact,
    register_software_run_output_artifact,
)
from agent.runtime_core.optimization_closure import (
    finalize_optimization_workflow,
)
from agent.tools.simulation_control.tools import _handle_update_workflow_step_status
from agent.tools.palm.tools import (
    _handle_list_wrf_outputs_for_wrf4palm,
    _resolve_wrf4palm_source,
)
from agent.tools.validation.tools import _persist_validation_report
from agent.tools.wrf.tools import _complete_wrf_execution_workflow
from app.common.artifact import ArtifactManager, _filesystem_path
from app.common.config_version import ConfigVersionManager
from app.common.conversation import ConversationManager
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.software_run import SoftwareRunManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager


# 创建测试所需的 Project、Conversation、SimulationCase 和 WorkflowStep。
def _prepare_scope(tmp_path: Path, monkeypatch) -> tuple[str, str, str, str]:
    monkeypatch.setattr(StateManager, "_projects_root", tmp_path / "projects")
    project_id = "project_closure"
    conversation_id = "conversation_closure"
    simulation_case_id = "simulation_closure"
    workflow_step_id = "step_closure"
    ProjectManager.create_project(project_id, name="生命周期闭环测试")
    ConversationManager.create_conversation(project_id, conversation_id, title="测试对话")
    SimulationCaseManager.create_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
        title="测试案例",
        objective="验证生命周期关联",
    )
    WorkflowStepManager.create_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        order_index=1,
        title="执行模拟",
    )
    return project_id, conversation_id, simulation_case_id, workflow_step_id


# 创建并激活一个可供 SoftwareRun 使用的 ConfigVersion。
def _create_active_config(
    scope: tuple[str, str, str, str],
    tmp_path: Path,
    *,
    config_type: str,
    config_id: str,
    filename: str,
) -> tuple[str, str]:
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope
    config_path = tmp_path / filename
    config_path.write_text(f"{config_type}=test\n", encoding="utf-8")
    config_artifact = ArtifactManager.create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        f"artifact_{config_id}",
        name=filename,
        artifact_type=config_type,
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_file", "path": str(config_path)}],
        lifecycle_status="available",
    )
    ConfigVersionManager.create_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        config_id,
        config_type=config_type,
        config_artifact_ids=[config_artifact.artifact_id],
    )
    validation_path = tmp_path / f"{config_id}_validation.json"
    validation_path.write_text("{}", encoding="utf-8")
    validation_artifact = ArtifactManager.create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        f"validation_{config_id}",
        artifact_type="config_validation",
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_file", "path": str(validation_path)}],
        lifecycle_status="available",
    )
    ConfigVersionManager.begin_validation(
        project_id, conversation_id, simulation_case_id, config_id
    )
    ConfigVersionManager.record_validation_result(
        project_id,
        conversation_id,
        simulation_case_id,
        config_id,
        validation_artifact.artifact_id,
        passed=True,
    )
    ConfigVersionManager.activate_config_version(
        project_id, conversation_id, simulation_case_id, config_id
    )
    return config_id, config_artifact.artifact_id


# 验证 Artifact 创建和存在性检查会更新 WorkflowStep 与 Artifact 状态。
def test_artifact_updates_workflow_step_and_verification_status(tmp_path, monkeypatch):
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope
    output_path = tmp_path / "result.nc"
    output_path.write_text("result", encoding="utf-8")

    artifact = ArtifactManager.create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        "artifact_result",
        artifact_type="wrf_output",
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_file", "path": str(output_path)}],
        lifecycle_status="available",
    )
    step = WorkflowStepManager.get_workflow_step(
        project_id, conversation_id, simulation_case_id, workflow_step_id
    )
    assert step is not None
    assert artifact.artifact_id in step.output_artifact_ids

    verification = ArtifactManager.verify_artifact(
        project_id, conversation_id, simulation_case_id, artifact.artifact_id
    )
    assert verification["verified"] is True
    assert verification["lifecycle_status"] == "verified"


def test_artifact_publication_supports_windows_long_paths(tmp_path, monkeypatch):
    """A deeply nested optimization bundle is published as ZIP plus manifest."""
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope
    case_dir = StateManager._resolve(
        project_id,
        "conversations",
        conversation_id,
        "simulation_cases",
        simulation_case_id,
    )
    source_dir = case_dir / "work" / "agent_run" / "optimization"
    nested_file = (
        source_dir
        / "comparisons"
        / ("swrun_" + "x" * 80)
        / ("evidence_" + "z" * 80 + ".json")
    )
    filesystem_file = _filesystem_path(nested_file)
    filesystem_file.parent.mkdir(parents=True)
    filesystem_file.write_text(
        "{}",
        encoding="utf-8",
    )
    assert len(str(nested_file)) > 260
    artifact_id = "artifact_" + "y" * 70

    artifact = ArtifactManager.publish_local_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact_id,
        [source_dir],
        artifact_type="optimization_bundle",
        workflow_step_id=workflow_step_id,
        category="optimization",
    )

    assert len(artifact.locations) == 2
    assert all(item["kind"] == "local_file" for item in artifact.locations)
    archive_location = next(
        item["path"]
        for item in artifact.locations
        if item["path"].endswith(".zip")
    )
    manifest_location = next(
        item["path"]
        for item in artifact.locations
        if item["path"].endswith(".manifest.json")
    )
    assert not archive_location.startswith("\\\\?\\")
    assert _filesystem_path(archive_location).is_file()
    manifest = json.loads(
        _filesystem_path(manifest_location).read_text(encoding="utf-8")
    )
    expected_name = nested_file.relative_to(source_dir).as_posix()
    assert manifest["file_count"] == 1
    assert manifest["files"][0]["path"] == expected_name
    with _filesystem_path(archive_location).open("rb") as archive_file:
        with zipfile.ZipFile(archive_file) as archive:
            assert expected_name in archive.namelist()
            assert "_wpagent_manifest.json" in archive.namelist()
            assert archive.read(expected_name) == b"{}"


def test_optimization_gate_controls_workflow_step_status(tmp_path, monkeypatch):
    """Runtime blocks invalid optimization and completes only valid closure."""
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope
    WorkflowStepManager.update_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        {"lifecycle_status": "running", "status_reason": "优化中"},
    )
    workdir = tmp_path / "optimization"
    bundle = workdir / "comparisons" / "run-candidate"
    bundle.mkdir(parents=True)
    report = bundle / "bundle_validation.json"
    report.write_text(
        json.dumps({"valid": False, "completion_allowed": False}),
        encoding="utf-8",
    )

    blocked = finalize_optimization_workflow(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        workdir=workdir,
        artifact_publish_status="failed",
    )
    assert blocked["lifecycle_status"] == "blocked"
    step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
    )
    assert step is not None and step.lifecycle_status == "blocked"

    report.write_text(
        json.dumps({"valid": True, "completion_allowed": True}),
        encoding="utf-8",
    )
    completed = finalize_optimization_workflow(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        workdir=workdir,
        artifact_publish_status="succeeded",
    )
    assert completed["lifecycle_status"] == "completed"
    step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
    )
    assert step is not None and step.lifecycle_status == "completed"


# 验证 SoftwareRun 会绑定 active 配置、输入、输出、日志和外部引用。
def test_software_run_has_complete_provenance(tmp_path, monkeypatch):
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope
    wps_id, wps_artifact_id = _create_active_config(
        scope,
        tmp_path,
        config_type="wps_namelist",
        config_id="config_wps",
        filename="namelist.wps",
    )
    wrf_id, wrf_artifact_id = _create_active_config(
        scope,
        tmp_path,
        config_type="wrf_namelist",
        config_id="config_wrf",
        filename="namelist.input",
    )
    era5_dir = tmp_path / "era5"
    era5_dir.mkdir()
    era5_artifact = ArtifactManager.create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        "artifact_era5",
        artifact_type="era5_input",
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_directory", "path": str(era5_dir)}],
        lifecycle_status="available",
    )

    run = ensure_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "WRF",
        software_run_id="software_run_test",
    )
    run, staged_dir = bind_software_run_inputs(
        project_id,
        conversation_id,
        simulation_case_id,
        run.software_run_id,
        required_config_types=["wps_namelist", "wrf_namelist"],
        input_artifact_ids=[era5_artifact.artifact_id],
    )
    assert run.config_version_ids == [wps_id, wrf_id]
    assert set(run.input_artifact_ids) == {
        wps_artifact_id,
        wrf_artifact_id,
        era5_artifact.artifact_id,
    }
    assert (Path(staged_dir) / "namelist.wps").is_file()
    assert (Path(staged_dir) / "namelist.input").is_file()

    register_software_run_external_ref(
        project_id,
        conversation_id,
        simulation_case_id,
        run.software_run_id,
        ref_type="remote_run_directory",
        provider="ssh",
        external_id=run.software_run_id,
        uri="/remote/run/software_run_test",
    )
    register_software_run_log_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        run.software_run_id,
        workflow_step_id=workflow_step_id,
        software_name="WRF",
        remote_paths=["/remote/run/software_run_test/rsl.error.0000"],
    )
    register_software_run_output_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        run.software_run_id,
        workflow_step_id=workflow_step_id,
        artifact_type="wrf_output",
        remote_path="/remote/run/software_run_test",
    )
    stored = SoftwareRunManager.get_software_run(
        project_id, conversation_id, simulation_case_id, run.software_run_id
    )
    assert stored is not None
    assert len(stored.external_ref_ids) == 1
    assert len(stored.log_artifact_ids) == 1
    assert len(stored.output_artifact_ids) == 1

    step = WorkflowStepManager.get_workflow_step(
        project_id, conversation_id, simulation_case_id, workflow_step_id
    )
    assert step is not None
    assert era5_artifact.artifact_id in step.input_artifact_ids
    assert stored.output_artifact_ids[0] in step.output_artifact_ids


# 验证 WRF 运行会自动把当前案例登记的雷达观测复制到独立配置快照。
def test_software_run_automatically_stages_registered_radar_obs(tmp_path, monkeypatch):
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope
    _create_active_config(
        scope,
        tmp_path,
        config_type="wps_namelist",
        config_id="config_wps",
        filename="namelist.wps",
    )
    _create_active_config(
        scope,
        tmp_path,
        config_type="wrf_namelist",
        config_id="config_wrf",
        filename="namelist.input",
    )
    radar_obs = tmp_path / "radar.obs"
    radar_obs.write_text("radar observation", encoding="utf-8")
    artifact = ArtifactManager.create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        "artifact_radar_obs",
        artifact_type="radar_obs",
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_file", "path": str(radar_obs)}],
        lifecycle_status="available",
    )

    run = ensure_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "WRF",
        software_run_id="software_run_radar",
    )
    run, staged_dir = bind_software_run_inputs(
        project_id,
        conversation_id,
        simulation_case_id,
        run.software_run_id,
        required_config_types=["wps_namelist", "wrf_namelist"],
    )

    assert artifact.artifact_id in run.input_artifact_ids
    assert (Path(staged_dir) / "radar.obs").read_text(encoding="utf-8") == "radar observation"
    assert run.metadata["auto_bound_radar_artifact_ids"] == [artifact.artifact_id]


# 验证长雷达文件名不会让 SoftwareRun 输入绑定触发 Windows MAX_PATH 错误。
def test_software_run_compacts_long_radar_obs_staging_name(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "agent.records.software_run_records._SAFE_STAGED_PATH_LENGTH",
        80,
    )
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope
    _create_active_config(
        scope,
        tmp_path,
        config_type="wps_namelist",
        config_id="config_wps_long_obs",
        filename="namelist.wps",
    )
    _create_active_config(
        scope,
        tmp_path,
        config_type="wrf_namelist",
        config_id="config_wrf_long_obs",
        filename="namelist.input",
    )

    long_name = "radar_425d5483-5a7d-6ae3-d96a-5add690d97d9_20260715_000000.obs"
    radar_obs = tmp_path / long_name
    radar_obs.write_text("long radar observation", encoding="utf-8")
    artifact = ArtifactManager.create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        "artifact_long_radar_obs",
        artifact_type="radar_obs",
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_file", "path": str(radar_obs)}],
        lifecycle_status="available",
    )

    run = ensure_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "WRF",
        software_run_id="software_run_long_radar",
    )
    run, staged_dir = bind_software_run_inputs(
        project_id,
        conversation_id,
        simulation_case_id,
        run.software_run_id,
        required_config_types=["wps_namelist", "wrf_namelist"],
    )

    staged_obs = list(Path(staged_dir).glob("*.obs"))
    assert len(staged_obs) == 1
    assert staged_obs[0].name.startswith("obs_")
    assert staged_obs[0].read_text(encoding="utf-8") == "long radar observation"
    assert run.metadata["staged_auxiliary_inputs"] == [{
        "artifact_id": artifact.artifact_id,
        "source_path": str(radar_obs),
        "staged_path": str(staged_obs[0]),
    }]


# 验证 DownloadRun 完成后会登记输出目录且重复轮询保持幂等。
def test_download_run_completion_registers_output_artifact(tmp_path, monkeypatch):
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope
    output_dir = tmp_path / "era5_download"
    output_dir.mkdir()
    (output_dir / "2d_20260713_1.grib").write_text("2d", encoding="utf-8")
    (output_dir / "3d_20260713_1.grib").write_text("3d", encoding="utf-8")

    run = create_download_run(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id=workflow_step_id,
        service_result={
            "status": "running",
            "job_id": "era5_service_test",
            "job_dir": str(tmp_path / "job"),
            "output_dir": str(output_dir),
        },
    )
    completed = sync_download_run_from_service(
        project_id,
        conversation_id,
        simulation_case_id,
        run.download_run_id,
        {
            "status": "completed",
            "params": {"output_dir": str(output_dir)},
            "progress": {"completed": 2, "total": 2},
        },
    )
    assert completed is not None
    assert completed.lifecycle_status == "completed"
    assert len(completed.output_artifact_ids) == 1

    repeated = sync_download_run_from_service(
        project_id,
        conversation_id,
        simulation_case_id,
        run.download_run_id,
        {"status": "completed", "params": {"output_dir": str(output_dir)}},
    )
    assert repeated is not None
    assert repeated.output_artifact_ids == completed.output_artifact_ids


# 验证下载服务即使报告完成，没有真实输出文件时也不能进入 completed。
def test_download_run_without_output_is_failed(tmp_path, monkeypatch):
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope

    run = create_download_run(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id=workflow_step_id,
        service_result={
            "status": "completed",
            "output_dir": str(tmp_path / "missing_output"),
        },
    )

    assert run.lifecycle_status == "failed"
    assert run.output_artifact_ids == []
    assert run.metadata["output_validation"] == "completed_service_without_local_output"


# 验证 LLM 可通过已有工具在完成最后一步时同步完成整个 SimulationCase。
def test_status_tool_closes_workflow_step_and_simulation_case(tmp_path, monkeypatch):
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope

    running = _handle_update_workflow_step_status.entrypoint(
        lifecycle_status="running",
        status_reason="开始执行用户要求的最后一步",
        workflow_step_id=workflow_step_id,
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    )
    assert '"status": "ok"' in running

    completed = _handle_update_workflow_step_status.entrypoint(
        lifecycle_status="completed",
        status_reason="最后一步产物已经生成并检查",
        simulation_case_lifecycle_status="completed",
        simulation_case_status_reason="用户要求的全部目标均已满足",
        workflow_step_id=workflow_step_id,
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    )
    assert '"status": "ok"' in completed

    step = WorkflowStepManager.get_workflow_step(
        project_id, conversation_id, simulation_case_id, workflow_step_id
    )
    simulation_case = SimulationCaseManager.get_simulation_case(
        project_id, conversation_id, simulation_case_id
    )
    assert step is not None and step.lifecycle_status == "completed"
    assert simulation_case is not None
    assert simulation_case.lifecycle_status == "completed"
    assert simulation_case.active_workflow_step_id is None


# 验证 WRF4PALM 候选来自 SoftwareRun/Artifact，而不是扫描旧 trial 目录。
def test_wrf4palm_lists_lifecycle_outputs(tmp_path, monkeypatch):
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope
    run = ensure_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "WRF",
        software_run_id="wrf_for_wrf4palm",
    )
    output_dir = tmp_path / "wrf_output"
    output_dir.mkdir()
    (output_dir / "wrfout_d01_2026-07-13_00_00_00").write_text(
        "wrfout", encoding="utf-8"
    )
    artifact = register_software_run_output_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        run.software_run_id,
        workflow_step_id=workflow_step_id,
        artifact_type="wrf_output",
        local_path=str(output_dir),
    )
    SoftwareRunManager.update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        run.software_run_id,
        {"lifecycle_status": "running"},
    )
    SoftwareRunManager.update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        run.software_run_id,
        {"lifecycle_status": "completed"},
    )

    result = _handle_list_wrf_outputs_for_wrf4palm.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    )
    assert run.software_run_id in result
    assert artifact.artifact_id in result
    assert "run_index" not in result


# 验证 PALM 案例可以按完整来源作用域读取另一个 Project 中的 WRF 产物。
def test_wrf4palm_resolves_cross_project_source(tmp_path, monkeypatch):
    source_scope = _prepare_scope(tmp_path, monkeypatch)
    source_project, source_conversation, source_case, source_step = source_scope
    source_run = ensure_software_run(
        source_project,
        source_conversation,
        source_case,
        source_step,
        "WRF",
        software_run_id="wrf_cross_project",
    )
    output_dir = tmp_path / "cross_project_wrf_output"
    output_dir.mkdir()
    (output_dir / "wrfout_d04_2026-05-22_06_00_00").write_text(
        "wrfout", encoding="utf-8"
    )
    source_artifact = register_software_run_output_artifact(
        source_project,
        source_conversation,
        source_case,
        source_run.software_run_id,
        workflow_step_id=source_step,
        artifact_type="wrf_output",
        local_path=str(output_dir),
    )
    SoftwareRunManager.update_software_run(
        source_project,
        source_conversation,
        source_case,
        source_run.software_run_id,
        {"lifecycle_status": "running"},
    )
    SoftwareRunManager.update_software_run(
        source_project,
        source_conversation,
        source_case,
        source_run.software_run_id,
        {"lifecycle_status": "completed"},
    )

    target_project = "project_palm_target"
    target_conversation = "conversation_palm_target"
    target_case = "simulation_palm_target"
    ProjectManager.create_project(target_project, name="PALM target")
    ConversationManager.create_conversation(
        target_project, target_conversation, title="PALM target"
    )
    SimulationCaseManager.create_simulation_case(
        target_project,
        target_conversation,
        target_case,
        title="PALM target",
    )

    result = json.loads(_handle_list_wrf_outputs_for_wrf4palm.entrypoint(
        project_id=target_project,
        conversation_id=target_conversation,
        simulation_case_id=target_case,
        source_project_id=source_project,
        source_conversation_id=source_conversation,
        source_simulation_case_id=source_case,
    ))
    assert result["total"] == 1
    assert result["wrf_outputs"][0]["source_project_id"] == source_project
    assert result["wrf_outputs"][0]["source_conversation_id"] == source_conversation

    resolved_run, resolved_artifact = _resolve_wrf4palm_source(
        source_project,
        source_conversation,
        source_case,
        source_run.software_run_id,
        source_artifact.artifact_id,
    )
    assert resolved_run.software_run_id == source_run.software_run_id
    assert resolved_artifact.artifact_id == source_artifact.artifact_id


# 验证每次输出验证都会形成独立 Artifact，并回写 SoftwareRun。
def test_validation_report_is_lifecycle_artifact(tmp_path, monkeypatch):
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope
    run = ensure_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "WRF",
        software_run_id="wrf_validation_run",
    )
    report = _persist_validation_report(
        project_id,
        conversation_id,
        simulation_case_id,
        run,
        workflow_step_id,
        '{"status":"failed","passed":false,"summary":"missing output"}',
        stage="wrf",
        scope="local",
        level=1,
    )
    assert '"artifact_id"' in report

    stored = SoftwareRunManager.get_software_run(
        project_id, conversation_id, simulation_case_id, run.software_run_id
    )
    assert stored is not None and len(stored.output_artifact_ids) == 1
    artifact = ArtifactManager.get_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        stored.output_artifact_ids[0],
    )
    assert artifact is not None
    assert artifact.artifact_type == "wrf_output_validation"
    assert Path(artifact.locations[0]["path"]).is_file()


# 验证中英文规划标题都能绑定到专用验证步骤，并以 L1/L2 完成基础闭环。
def test_wrf_validation_levels_close_dedicated_workflow_step(tmp_path, monkeypatch):
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, execution_step_id = scope
    validation_step = WorkflowStepManager.create_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        "step_wrf_validation",
        order_index=2,
        title="WRF 输出验证",
        depends_on_step_ids=[execution_step_id],
        metadata={"stage": "output-validation"},
    )
    run = ensure_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        execution_step_id,
        "WRF",
        software_run_id="wrf_validation_closure_run",
    )

    l1 = json.loads(_persist_validation_report(
        project_id,
        conversation_id,
        simulation_case_id,
        run,
        execution_step_id,
        '{"status":"ok","passed":true,"summary":"L1 passed"}',
        stage="wrf",
        scope="local",
        level=1,
    ))
    assert l1["next_required_level"] == "L2"
    assert l1["must_continue_validation"] is True
    assert l1["workflow_step_completion_allowed"] is False
    artifact = ArtifactManager.get_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        l1["artifact_id"],
    )
    assert artifact is not None
    assert artifact.workflow_step_id == validation_step.workflow_step_id
    stored_step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        validation_step.workflow_step_id,
    )
    assert stored_step is not None and stored_step.lifecycle_status == "running"

    premature = json.loads(_handle_update_workflow_step_status.entrypoint(
        lifecycle_status="completed",
        status_reason="尝试提前完成验证",
        workflow_step_id=validation_step.workflow_step_id,
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert premature["status"] == "error"
    assert "L2" in premature["error"]

    run = SoftwareRunManager.get_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        run.software_run_id,
    )
    assert run is not None
    l2 = json.loads(_persist_validation_report(
        project_id,
        conversation_id,
        simulation_case_id,
        run,
        validation_step.workflow_step_id,
        '{"status":"ok","passed":true,"summary":"L2 passed"}',
        stage="wrf",
        scope="local",
        level=2,
    ))
    assert l2["next_required_level"] is None
    assert l2["required_next_inputs"] == []
    assert l2["must_continue_validation"] is False
    assert l2["workflow_step_completion_allowed"] is True
    stored_step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        validation_step.workflow_step_id,
    )
    assert stored_step is not None
    assert stored_step.lifecycle_status == "completed"

    case_completion = json.loads(_handle_update_workflow_step_status.entrypoint(
        simulation_case_lifecycle_status="completed",
        simulation_case_status_reason="L1 和 L2 基础验证已通过",
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert case_completion["status"] == "ok"

    run = SoftwareRunManager.get_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        run.software_run_id,
    )
    assert run is not None
    l3 = json.loads(_persist_validation_report(
        project_id,
        conversation_id,
        simulation_case_id,
        run,
        validation_step.workflow_step_id,
        '{"status":"failed","passed":false,"summary":"L3 optional check failed"}',
        stage="wrf",
        scope="local",
        level=3,
    ))
    assert l3["missing_validation_levels"] == []
    assert l3["must_continue_validation"] is False
    assert l3["workflow_step_completion_allowed"] is True
    stored_step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        validation_step.workflow_step_id,
    )
    assert stored_step is not None
    assert stored_step.lifecycle_status == "completed"


# 验证终态不能回退，失败重试必须创建新记录。
def test_terminal_lifecycle_states_do_not_go_back(tmp_path, monkeypatch):
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope
    run = ensure_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "WRF",
        software_run_id="terminal_run",
    )
    SoftwareRunManager.update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        run.software_run_id,
        {"lifecycle_status": "failed"},
    )
    with pytest.raises(ValueError, match="不允许的 SoftwareRun 状态转换"):
        SoftwareRunManager.update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            run.software_run_id,
            {"lifecycle_status": "running"},
        )


# 验证同步运行 WRF 成功后会完成执行步骤，并跳过重复监控步骤。
def test_wrf_success_closes_execution_and_advances_past_monitoring(
    tmp_path,
    monkeypatch,
):
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, execution_step_id = scope
    monitor = WorkflowStepManager.create_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        "step_monitor",
        order_index=2,
        title="wrf-job-monitoring",
        depends_on_step_ids=[execution_step_id],
        make_active=False,
    )
    collection = WorkflowStepManager.create_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        "step_collection",
        order_index=3,
        title="wrf-output-collection",
        depends_on_step_ids=[monitor.workflow_step_id],
        make_active=False,
    )

    _complete_wrf_execution_workflow(
        project_id,
        conversation_id,
        simulation_case_id,
        execution_step_id,
    )

    execution = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        execution_step_id,
    )
    monitor = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        monitor.workflow_step_id,
    )
    simulation_case = SimulationCaseManager.get_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
    )
    assert execution is not None and execution.lifecycle_status == "completed"
    assert monitor is not None and monitor.lifecycle_status == "skipped"
    assert simulation_case is not None
    assert simulation_case.active_workflow_step_id == collection.workflow_step_id
