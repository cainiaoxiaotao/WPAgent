"""远程命令策略和 SimulationCase 范围测试。"""

from __future__ import annotations

import json

from agent.tools import get_tool_names_for_groups
from agent.tools.remote_control.tools import _handle_limited_ssh_execute
from app.capabilities.remote_access.policy import RemoteCommandPolicy


class _FakeClient:
    """记录测试命令，不建立真实 SSH 连接。"""

    def __init__(self):
        self.commands = []

    def ensure_directory(self, path):
        return None

    def execute(self, command: str, cwd: str = "", timeout: int = 300):
        self.commands.append({"command": command, "cwd": cwd, "timeout": timeout})
        return 0, "OK", ""


# 验证配置目录内的命令允许执行，越界路径被拒绝。
def test_remote_policy_enforces_configured_roots():
    policy = RemoteCommandPolicy(
        ["/workspace"],
        "/workspace/projects/project_a/cases/simulation_a",
    )
    assert policy.validate("grep CFL rsl.error.0000", cwd="wrf/run").allowed is True
    assert policy.validate("cat /etc/passwd", cwd=".").allowed is False
    assert policy.validate("sudo rm -rf /", cwd=".").allowed is False


# 验证 ssh_execute 使用 SimulationCase 远程目录和配置中的唯一 SSH 连接。
def test_ssh_execute_uses_simulation_case_scope(monkeypatch):
    fake = _FakeClient()
    monkeypatch.setattr(
        "agent.tools.remote_control.tools._load_remote_config",
        lambda: {
            "ssh_alias": "fake",
            "workspace_root": "/workspace",
            "wrf_home": "/workspace",
            "allowed_roots": ["/workspace"],
        },
    )
    monkeypatch.setattr(
        "app.services.ssh_skill_client.get_shared_client",
        lambda alias: fake,
    )

    result = json.loads(_handle_limited_ssh_execute.entrypoint(
        project_id="project_a",
        conversation_id="conversation_a",
        simulation_case_id="simulation_a",
        command="ls -lh",
        cwd="wrf/run",
    ))
    assert result["status"] == "ok"
    assert fake.commands[0]["cwd"] == "/workspace/projects/project_a/cases/simulation_a/wrf/run"


# 验证远程工具组不再包含旧 Job 控制工具。
def test_remote_tool_group_has_current_tools_only():
    names = set(get_tool_names_for_groups(["remote"]))
    assert {"ssh_execute", "upload_file", "download_file", "list_remote_files"} <= names
    assert "create_job" not in names
