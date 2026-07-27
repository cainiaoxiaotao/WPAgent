"""可视化报告和经验候选生命周期测试。"""

from __future__ import annotations

import json
from pathlib import Path

from agent.tools import get_tool_names_for_groups
from agent.tools.experience_control.tools import _handle_extract_experience_candidates
from agent.tools.report_control.tools import _handle_generate_simulation_report
from app.common.artifact import ArtifactManager
from app.common.conversation import ConversationManager
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager


# 创建报告和经验提取所需的完整生命周期范围。
def _prepare_scope(tmp_path, monkeypatch) -> tuple[str, str, str, str]:
    monkeypatch.setattr(StateManager, "_projects_root", tmp_path / "projects")
    ids = ("project_report", "conversation_report", "simulation_report", "step_report")
    ProjectManager.create_project(ids[0])
    ConversationManager.create_conversation(ids[0], ids[1])
    SimulationCaseManager.create_simulation_case(ids[0], ids[1], ids[2])
    WorkflowStepManager.create_workflow_step(ids[0], ids[1], ids[2], ids[3], order_index=1)
    return ids


# 创建一份可供报告工具使用的模拟输出 Artifact。
def _create_output(scope, tmp_path):
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope
    output_path = tmp_path / "palm_3d.nc"
    output_path.write_text("fake output", encoding="utf-8")
    return ArtifactManager.create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        "palm_output_test",
        name="PALM output",
        artifact_type="palm_output",
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_file", "path": str(output_path)}],
        lifecycle_status="verified",
    )


# 验证报告和经验候选都登记为当前生命周期下的 Artifact。
def test_report_and_experience_are_registered_artifacts(tmp_path, monkeypatch):
    scope = _prepare_scope(tmp_path, monkeypatch)
    project_id, conversation_id, simulation_case_id, workflow_step_id = scope
    output = _create_output(scope, tmp_path)
    figure_work_dir = StateManager.ensure_dir(
        project_id,
        "conversations",
        conversation_id,
        "simulation_cases",
        simulation_case_id,
        "work",
        "agent_run_report",
    )
    figure_path = figure_work_dir / "summary.png"
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (16, 16), color=(255, 255, 255))
    ImageDraw.Draw(image).line((1, 14, 14, 1), fill=(20, 80, 160), width=2)
    image.save(figure_path)
    figure = ArtifactManager.publish_local_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        "figure_artifact_test",
        [figure_path],
        name="Summary figure",
        artifact_type="plot",
        workflow_step_id=workflow_step_id,
    )

    report_result = json.loads(_handle_generate_simulation_report.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        output_artifact_ids_json=json.dumps([output.artifact_id]),
        figure_artifact_ids_json=json.dumps([figure.artifact_id]),
    ))
    assert report_result["status"] == "ok"
    assert Path(report_result["artifact"]["locations"][0]["path"]).is_file()
    assert report_result["artifact"]["content_urls"][0]["url"].startswith("/api/projects/")

    experience_result = json.loads(_handle_extract_experience_candidates.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
    ))
    assert experience_result["status"] == "ok"
    assert experience_result["artifact"]["artifact_type"] == "experience_candidates"


# 验证报告与经验工具仍处于原有工具组。
def test_reporting_and_experience_tool_groups_registered():
    assert "generate_simulation_report" in get_tool_names_for_groups(["plot"])
    assert "publish_artifact" in get_tool_names_for_groups(["plot"])
    assert "extract_experience_candidates" in get_tool_names_for_groups(["evolution"])
