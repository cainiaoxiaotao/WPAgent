"""active context、job_control 和 remote_control 测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.capabilities.remote_access.policy import RemoteCommandPolicy
from app.common.context import RuntimeContextManager
from app.common.state import StateManager
from agent.tools import get_tool_names_for_groups
from agent.tools.control_tools import (
    _handle_create_case,
    _handle_get_active_case,
    _handle_set_active_case,
)
from agent.tools.job_control_tools import (
    _handle_cancel_job,
    _handle_create_job,
    _handle_get_job_status,
    _handle_list_jobs,
    _handle_update_job_status,
)
from agent.tools.plan_control_tools import _handle_create_plan
from agent.tools.remote_control_tools import (
    _handle_limited_ssh_execute,
    _handle_list_remote_files,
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


def test_create_case_sets_active_context(tmp_root: Path):
    result = _loads(_handle_create_case.entrypoint(
        project_id="proj",
        case_id="case_001",
    ))

    assert result["status"] == "ok"
    assert result["runtime_context"]["active_case_id"] == "case_001"
    context = RuntimeContextManager.get_context("proj")
    assert context["active_case_id"] == "case_001"


def test_set_and_get_active_case(tmp_root: Path):
    _handle_create_case.entrypoint(project_id="proj", case_id="case_001")
    _handle_create_case.entrypoint(project_id="proj", case_id="case_002")

    activated = _loads(_handle_set_active_case.entrypoint(
        project_id="proj",
        case_id="case_002",
    ))
    assert activated["status"] == "ok"
    assert activated["runtime_context"]["active_case_id"] == "case_002"

    active = _loads(_handle_get_active_case.entrypoint(project_id="proj"))
    assert active["case"]["case_id"] == "case_002"


def test_create_plan_sets_active_plan_context(tmp_root: Path):
    _handle_create_case.entrypoint(project_id="proj", case_id="case_001")
    result = _loads(_handle_create_plan.entrypoint(
        project_id="proj",
        case_id="case_001",
        plan_id="plan_001",
        template="wrf",
    ))

    assert result["status"] == "ok"
    assert result["runtime_context"]["active_case_id"] == "case_001"
    assert result["runtime_context"]["active_plan_id"] == "plan_001"


def test_job_control_lifecycle(tmp_root: Path):
    _handle_create_case.entrypoint(project_id="proj", case_id="case_001")
    created = _loads(_handle_create_job.entrypoint(
        project_id="proj",
        case_id="case_001",
        job_id="job_001",
        job_type="wrf",
        status="pending",
        remote_ref_json='{"remote_id":"123","ssh_alias":"wrf-server","remote_dir":"/remote/job"}',
    ))
    assert created["status"] == "ok"
    assert created["job"]["remote_ref"]["remote_id"] == "123"

    updated = _loads(_handle_update_job_status.entrypoint(
        project_id="proj",
        case_id="case_001",
        job_id="job_001",
        status="running",
    ))
    assert updated["job"]["status"] == "running"

    loaded = _loads(_handle_get_job_status.entrypoint(
        project_id="proj",
        case_id="case_001",
        job_id="job_001",
    ))
    assert loaded["job"]["status"] == "running"

    listed = _loads(_handle_list_jobs.entrypoint(
        project_id="proj",
        case_id="case_001",
        status="running",
    ))
    assert listed["count"] == 1

    cancelled = _loads(_handle_cancel_job.entrypoint(
        project_id="proj",
        case_id="case_001",
        job_id="job_001",
        reason="test",
    ))
    assert cancelled["job"]["status"] == "cancelled"


def test_remote_policy_allows_readonly_case_commands():
    policy = RemoteCommandPolicy("/workspace/projects/proj/cases/case_001")
    decision = policy.validate("grep CFL rsl.error.0000 | tail -n 20", cwd="wrf/run")

    assert decision.allowed is True
    assert decision.normalized_cwd == "/workspace/projects/proj/cases/case_001/wrf/run"


def test_remote_policy_rejects_dangerous_or_outside_commands():
    policy = RemoteCommandPolicy("/workspace/projects/proj/cases/case_001")

    assert policy.validate("rm -rf wrfout*", cwd=".").allowed is False
    outside = policy.validate("cat /etc/passwd", cwd=".")
    assert outside.allowed is False
    assert "outside" in outside.reason or "forbidden" in outside.reason


class _FakeClient:
    def __init__(self):
        self.commands = []

    def status(self):
        return {"connected": True, "alias": "fake"}

    def execute(self, command: str, cwd: str = "", timeout: int = 300):
        self.commands.append({"command": command, "cwd": cwd, "timeout": timeout})
        return 0, "OK", ""


def test_limited_ssh_execute_uses_case_root_and_shared_client(monkeypatch):
    fake = _FakeClient()

    monkeypatch.setattr(
        "agent.tools.remote_control_tools._load_remote_config",
        lambda: {
            "ssh_alias": "fake",
            "workspace_root": "/workspace",
            "wrf_home": "/workspace",
        },
    )
    monkeypatch.setattr(
        "app.services.ssh_skill_client.get_shared_client",
        lambda alias: fake,
    )

    result = _loads(_handle_limited_ssh_execute.entrypoint(
        project_id="proj",
        case_id="case_001",
        command="ls -lh",
        cwd="wrf/run",
        purpose="inspect",
    ))

    assert result["status"] == "ok"
    assert fake.commands[0]["cwd"] == "/workspace/projects/proj/cases/case_001/wrf/run"


def test_limited_ssh_execute_rejects_disallowed_command(monkeypatch):
    monkeypatch.setattr(
        "agent.tools.remote_control_tools._load_remote_config",
        lambda: {
            "ssh_alias": "fake",
            "workspace_root": "/workspace",
            "wrf_home": "/workspace",
        },
    )

    result = _loads(_handle_limited_ssh_execute.entrypoint(
        project_id="proj",
        case_id="case_001",
        command="sudo rm -rf /",
    ))

    assert result["status"] == "rejected"


def test_list_remote_files_uses_limited_ssh(monkeypatch):
    fake = _FakeClient()
    monkeypatch.setattr(
        "agent.tools.remote_control_tools._load_remote_config",
        lambda: {
            "ssh_alias": "fake",
            "workspace_root": "/workspace",
            "wrf_home": "/workspace",
        },
    )
    monkeypatch.setattr(
        "app.services.ssh_skill_client.get_shared_client",
        lambda alias: fake,
    )

    result = _loads(_handle_list_remote_files.entrypoint(
        project_id="proj",
        case_id="case_001",
        pattern="*.nc",
    ))

    assert result["status"] == "ok"
    assert "find" in fake.commands[0]["command"]


def test_job_and_remote_tool_groups_registered():
    job_names = set(get_tool_names_for_groups(["job"]))
    remote_names = set(get_tool_names_for_groups(["remote"]))

    assert {
        "create_job",
        "get_job_status",
        "list_jobs",
        "update_job_status",
        "cancel_job",
    } <= job_names
    assert {
        "ssh_execute",
        "remote_connection_status",
        "check_remote_env",
        "upload_file",
        "download_file",
        "delete_remote_files",
        "list_remote_files",
    } <= remote_names
