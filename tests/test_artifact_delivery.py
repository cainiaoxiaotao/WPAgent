"""Artifact 不可变发布、内容指纹和 API 访问测试。"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest

from agent.api.app import create_app
from agent.tools.execution.tools import _handle_publish_artifact
from app.common.artifact import ArtifactManager
from app.common.conversation import ConversationManager
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager


# 创建 Artifact 测试所需的完整生命周期范围。
def _prepare_scope(tmp_path, monkeypatch) -> tuple[str, str, str, str, Path]:
    monkeypatch.setattr(StateManager, "_projects_root", tmp_path / "projects")
    project_id = "project_artifact"
    conversation_id = "conversation_artifact"
    simulation_case_id = "simulation_artifact"
    workflow_step_id = "step_artifact"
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
    )
    work_dir = StateManager.ensure_dir(
        project_id,
        "conversations",
        conversation_id,
        "simulation_cases",
        simulation_case_id,
        "work",
        "agent_run_artifact",
    )
    return project_id, conversation_id, simulation_case_id, workflow_step_id, work_dir


# 验证发布会复制工作文件、生成图片检查和稳定内容指纹。
def test_publish_local_artifact_is_immutable(tmp_path, monkeypatch):
    project_id, conversation_id, simulation_case_id, workflow_step_id, work_dir = (
        _prepare_scope(tmp_path, monkeypatch)
    )
    source_path = work_dir / "domain.png"
    image = Image.new("RGB", (32, 24), color=(255, 255, 255))
    ImageDraw.Draw(image).rectangle((4, 4, 27, 19), outline=(30, 120, 210), width=2)
    image.save(source_path)

    artifact = ArtifactManager.publish_local_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        "artifact_domain_v1",
        [source_path],
        name="Domain plot",
        artifact_type="plot",
        workflow_step_id=workflow_step_id,
    )
    published_path = Path(artifact.locations[0]["path"])
    assert published_path.is_file()
    assert published_path != source_path
    assert artifact.metadata["manifest_file_count"] == 1
    assert artifact.metadata["content_fingerprint"]
    assert artifact.metadata["image_checks"][0]["readable"] is True
    assert artifact.metadata["image_checks"][0]["nonblank"] is True

    Image.new("RGB", (32, 24), color=(220, 20, 20)).save(source_path)
    assert ArtifactManager.verify_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact.artifact_id,
    )["verified"] is True
    with pytest.raises(ValueError, match="artifact_id 已存在"):
        ArtifactManager.publish_local_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact.artifact_id,
            [source_path],
            artifact_type="plot",
        )


# 验证前端只能通过 Artifact ID 访问发布清单中的确切文件。
def test_artifact_content_api_uses_immutable_url(tmp_path, monkeypatch):
    project_id, conversation_id, simulation_case_id, workflow_step_id, work_dir = (
        _prepare_scope(tmp_path, monkeypatch)
    )
    source_path = work_dir / "metric.json"
    source_path.write_text('{"value": 1}', encoding="utf-8")
    artifact = ArtifactManager.publish_local_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        "artifact_metric_v1",
        [source_path],
        artifact_type="analysis_result",
        workflow_step_id=workflow_step_id,
    )

    client = TestClient(create_app())
    artifact_path = (
        f"/api/projects/{project_id}/conversations/{conversation_id}"
        f"/simulation-cases/{simulation_case_id}/artifacts/{artifact.artifact_id}"
    )
    metadata_response = client.get(artifact_path)
    assert metadata_response.status_code == 200
    content_url = metadata_response.json()["artifact"]["content_urls"][0]["url"]
    content_response = client.get(content_url)
    assert content_response.status_code == 200
    assert content_response.json() == {"value": 1}
    assert "immutable" in content_response.headers["cache-control"]
    assert content_response.headers["etag"]

    Path(artifact.locations[0]["path"]).write_text('{"value": 2}', encoding="utf-8")
    changed_response = client.get(content_url)
    assert changed_response.status_code == 400
    assert "内容已改变" in changed_response.json()["detail"]


# 验证 Artifact 位置不能指向当前 SimulationCase 之外的生成文件。
def test_publish_rejects_source_outside_case(tmp_path, monkeypatch):
    project_id, conversation_id, simulation_case_id, workflow_step_id, _ = (
        _prepare_scope(tmp_path, monkeypatch)
    )
    outside_path = tmp_path / "outside.txt"
    outside_path.write_text("outside", encoding="utf-8")
    with pytest.raises(ValueError, match="必须位于当前 SimulationCase"):
        ArtifactManager.publish_local_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            "artifact_outside",
            [outside_path],
            artifact_type="analysis_result",
            workflow_step_id=workflow_step_id,
        )


class _FakeUploadClient:
    """记录远程发布动作，不建立真实 SSH 连接。"""

    def __init__(self):
        self.commands = []
        self.uploads = []

    def execute(self, command: str, timeout: int = 300):
        self.commands.append(command)
        return 0, "OK", ""

    def upload_file(self, local_path: str, remote_path: str) -> bool:
        self.uploads.append((local_path, remote_path))
        return True


# 验证 publish_artifact 能把运行所需 driver 同时发布到远程 case 目录。
def test_publish_artifact_can_register_remote_driver_file(tmp_path, monkeypatch):
    project_id, conversation_id, simulation_case_id, workflow_step_id, work_dir = (
        _prepare_scope(tmp_path, monkeypatch)
    )
    source_path = work_dir / "fixed_static.nc"
    source_path.write_bytes(b"static")
    fake = _FakeUploadClient()
    monkeypatch.setattr(
        "app.services.ssh_skill_client.get_shared_client",
        lambda alias: fake,
    )

    remote_path = (
        "/home/user/Project/20260506_WRFAuto_server"
        f"/projects/{project_id}/cases/{simulation_case_id}"
        "/artifacts/palm_static_driver/fixed_static.nc"
    )
    result = json.loads(_handle_publish_artifact.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        artifact_type="palm_static_driver",
        source_paths_json=json.dumps([str(source_path)]),
        remote_target_path=remote_path,
    ))

    assert result["status"] == "succeeded"
    locations = result["artifact"]["locations"]
    assert {"kind": "remote_file", "path": remote_path} in locations
    assert any(location["kind"] == "local_file" for location in locations)
    assert fake.uploads == [(str(source_path), remote_path)]
