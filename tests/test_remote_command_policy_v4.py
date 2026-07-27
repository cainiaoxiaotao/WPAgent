"""Tests for the configured-root remote command policy."""

from __future__ import annotations

import json

from agent.tools.remote_control.tools import (
    _collect_remote_allowed_roots,
    _handle_limited_ssh_execute,
)
from app.capabilities.remote_access.policy import RemoteCommandPolicy


ALLOWED_ROOTS = [
    "/srv/wpagent",
    "/opt/palm",
    "/data/wps_geog",
]
CASE_ROOT = "/srv/wpagent/projects/proj/cases/case"


def test_policy_allows_confirmed_commands_inside_configured_roots():
    """Confirmed file, shell, interpreter, and process commands are allowed."""
    policy = RemoteCommandPolicy(ALLOWED_ROOTS, CASE_ROOT)
    commands = [
        "mkdir -p run",
        "cp input.nc run/input.nc",
        "mv run/input.nc run/renamed.nc",
        "rm -rf run",
        "python3 prepare.py",
        "bash run_wrf.sh",
        "kill 12345",
        "pkill wrf.exe",
        "perl convert.pl",
        "ruby helper.rb",
        "php helper.php",
    ]

    for command in commands:
        assert policy.validate(command).allowed is True, command


def test_policy_allows_other_configured_roots_and_local_executables():
    """Commands may use any configured remote root and executables under it."""
    policy = RemoteCommandPolicy(ALLOWED_ROOTS, CASE_ROOT)

    assert policy.validate("ls", cwd="/opt/palm").allowed is True
    assert policy.validate("cat /data/wps_geog/index", cwd=".").allowed is True
    assert policy.validate("./custom_solver", cwd="/opt/palm/bin").allowed is True


def test_policy_rejects_blacklisted_commands_and_path_escape():
    """Blacklisted commands and paths outside configured roots are rejected."""
    policy = RemoteCommandPolicy(ALLOWED_ROOTS, CASE_ROOT)

    assert policy.validate("sudo rm -rf run").allowed is False
    assert policy.validate("bash -c 'sudo rm -rf run'").allowed is False
    assert policy.validate("systemctl stop slurm").allowed is False
    assert policy.validate("cat /etc/passwd").allowed is False
    assert policy.validate("cp ../../../../../../secret.txt .").allowed is False
    assert policy.validate("rm -rf /").allowed is False
    assert policy.validate("cat $HOME/.ssh/config").allowed is False


def test_policy_allows_parent_paths_that_remain_in_a_configured_root():
    """Parent traversal is valid when its normalized path remains allowed."""
    policy = RemoteCommandPolicy(ALLOWED_ROOTS, CASE_ROOT)

    assert policy.validate("cp ../../shared/input.nc .").allowed is True


def test_remote_roots_only_include_declared_remote_posix_paths():
    """Local Windows paths and unrelated config strings are never remote roots."""
    config = {
        "wrf": {
            "home": "/srv/wpagent",
            "wps_geog_dir": "/data/wps_geog",
            "wps_dir": "WPS",
        },
        "palm": {"home": "/opt/palm"},
        "data": {
            "remote_path": "/srv/wpagent/data/ERA5",
            "local_path": "D:/workspace/data",
        },
        "server": {"ssh_alias": "wrf-server"},
        "custom": {
            "nested": [{"another_remote_path": "/shared/custom/input"}],
        },
    }

    roots = _collect_remote_allowed_roots(config)

    assert "/srv/wpagent" in roots
    assert "/data/wps_geog" in roots
    assert "/opt/palm" in roots
    assert "/srv/wpagent/data/ERA5" in roots
    assert "/shared/custom/input" in roots
    assert not any(root.startswith("D:") for root in roots)


class _FakeClient:
    """Minimal shared SSH client used by the remote tool test."""

    def __init__(self):
        self.ensured_directories: list[str] = []
        self.commands: list[dict] = []

    def ensure_directory(self, path: str) -> str:
        self.ensured_directories.append(path)
        return path

    def execute(self, command: str, cwd: str = "", timeout: int = 300):
        self.commands.append({"command": command, "cwd": cwd, "timeout": timeout})
        return 0, "OK", ""


def test_ssh_execute_bootstraps_case_directory(monkeypatch):
    """The generic SSH tool creates its case directory before the first cd."""
    fake = _FakeClient()
    monkeypatch.setattr(
        "agent.tools.remote_control.tools._load_remote_config",
        lambda: {
            "ssh_alias": "fake",
            "workspace_root": "/srv/wpagent",
            "wrf_home": "/srv/wpagent",
            "allowed_roots": ALLOWED_ROOTS,
        },
    )
    monkeypatch.setattr(
        "app.services.ssh_skill_client.get_shared_client",
        lambda alias: fake,
    )

    result = json.loads(_handle_limited_ssh_execute.entrypoint(
        project_id="proj",
        conversation_id="conv",
        simulation_case_id="case",
        command="mkdir -p wrf/run",
    ))

    assert result["status"] == "ok"
    assert fake.ensured_directories == [CASE_ROOT]
    assert fake.commands == [{
        "command": "mkdir -p wrf/run",
        "cwd": CASE_ROOT,
        "timeout": 300,
    }]
