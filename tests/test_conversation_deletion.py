"""Conversation 永久删除测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from agent.api.app import create_app
from app.common.agent_run import AgentRunManager
from app.common.conversation import ConversationManager
from app.common.project import ProjectManager
from app.common.state import StateManager


# 创建隔离的 Project 和 Conversation 测试目录。
def _prepare_scope(tmp_path, monkeypatch) -> tuple[str, str]:
    monkeypatch.setattr(StateManager, "_projects_root", tmp_path / "projects")
    project_id = "project_delete"
    conversation_id = "conversation_delete"
    ProjectManager.create_project(project_id)
    ConversationManager.create_conversation(project_id, conversation_id)
    return project_id, conversation_id


# 验证 API 删除会移除整个 Conversation 目录和 Project 活动引用。
def test_delete_conversation_removes_persisted_tree(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    conversation_root = ConversationManager.get_conversation_root(
        project_id,
        conversation_id,
    )
    nested_file = conversation_root / "simulation_cases" / "case_1" / "result.json"
    nested_file.parent.mkdir(parents=True)
    nested_file.write_text("{}", encoding="utf-8")

    response = TestClient(create_app()).delete(
        f"/api/projects/{project_id}/conversations/{conversation_id}"
    )

    assert response.status_code == 200
    assert response.json()["deleted"] is True
    assert not conversation_root.exists()
    project = ProjectManager.get_project(project_id)
    assert project is not None
    assert project.active_conversation_id is None


# 验证运行中的 AgentRun 会阻止删除，避免后台任务失去持久化目录。
def test_delete_conversation_rejects_active_agent_run(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    AgentRunManager.create_agent_run(
        project_id,
        conversation_id,
        "arun_active",
        lifecycle_status="running",
    )

    response = TestClient(create_app()).delete(
        f"/api/projects/{project_id}/conversations/{conversation_id}"
    )

    assert response.status_code == 409
    assert ConversationManager.get_conversation(project_id, conversation_id) is not None
