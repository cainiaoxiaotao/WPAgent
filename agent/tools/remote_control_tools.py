"""受限远程控制工具。

保留 LLM 可用的 ssh_execute，但把它限制在当前 project/case 的远程工作目录内，
并通过命令白名单控制可执行内容。SSH 连接由 SshSkillClient 全进程复用。
"""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path, PurePosixPath
from typing import Any

import yaml
from agno.tools import tool

from app.capabilities.remote_access.policy import (
    RemoteCommandPolicy,
    build_remote_case_root,
)
from app.common.artifact import ArtifactManager
from app.common.models import Artifact
from app.common.state import StateManager


_V4_ROOT = Path(__file__).resolve().parent.parent.parent
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def _json_response(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _error(exc: Exception) -> str:
    return _json_response({
        "status": "error",
        "error": str(exc),
        "error_type": exc.__class__.__name__,
    })


def _validate_id(value: str, field_name: str) -> None:
    if not value or not _SAFE_ID.match(value):
        raise ValueError(
            f"{field_name} 只能包含字母、数字、下划线、连字符和点，且长度不超过 128"
        )


def _load_remote_config() -> dict[str, Any]:
    cfg_path = _V4_ROOT / "config" / "user_config.yaml"
    if not cfg_path.exists():
        raise FileNotFoundError(f"配置文件不存在: {cfg_path}")
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    server_cfg = raw.get("server", {})
    wrf_cfg = raw.get("wrf", {})
    remote_cfg = raw.get("remote", {})
    workspace_root = (
        remote_cfg.get("workspace_root")
        or wrf_cfg.get("home")
        or "/tmp/wpagent"
    )
    return {
        "ssh_alias": server_cfg.get("ssh_alias", "wrf-server"),
        "workspace_root": str(workspace_root).rstrip("/"),
        "wrf_home": wrf_cfg.get("home", ""),
    }


def _remote_case_root(project_id: str, case_id: str) -> str:
    cfg = _load_remote_config()
    return build_remote_case_root(cfg["workspace_root"], project_id, case_id)


def _get_client(ssh_alias: str = ""):
    from app.services.ssh_skill_client import get_shared_client

    cfg = _load_remote_config()
    return get_shared_client(ssh_alias or cfg["ssh_alias"])


def _policy(project_id: str, case_id: str) -> RemoteCommandPolicy:
    return RemoteCommandPolicy(_remote_case_root(project_id, case_id))


def _safe_local_path(project_id: str, case_id: str, relative_path: str) -> Path:
    if not relative_path:
        raise ValueError("local_relative_path is required")
    base = StateManager._resolve(project_id, "cases", case_id)
    target = (base / relative_path).resolve()
    try:
        target.relative_to(base.resolve())
    except ValueError as exc:
        raise ValueError("local_relative_path escapes case root") from exc
    return target


@tool(name="remote_connection_status", show_result=True)
def _handle_remote_connection_status(ssh_alias: str = "") -> str:
    """查看 SSH 长连接状态。不会创建新命令执行任务。"""
    try:
        client = _get_client(ssh_alias)
        return _json_response({"status": "ok", "connection": client.status()})
    except Exception as exc:
        return _error(exc)


@tool(name="check_remote_env", show_result=True)
def _handle_check_remote_env() -> str:
    """检查远程 WRF 基础环境。内部复用 SSH 长连接。"""
    try:
        from app.functions.check_remote_env import check_remote_env

        return _json_response({"status": "ok", "result": check_remote_env()})
    except Exception as exc:
        return _error(exc)


@tool(name="ssh_execute", show_result=True)
def _handle_limited_ssh_execute(
    project_id: str,
    case_id: str,
    command: str,
    cwd: str = ".",
    timeout: int = 300,
    purpose: str = "",
    ssh_alias: str = "",
) -> str:
    """在远程 case 目录内执行受限 SSH 命令。

    只允许检查、诊断和轻量文件查看；不允许删除、修改、提交作业或访问 case
    根目录之外的路径。所有调用复用同一个 SSH 长连接。
    """
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        policy = _policy(project_id, case_id)
        decision = policy.validate(command, cwd)
        if not decision.allowed:
            return _json_response({
                "status": "rejected",
                "reason": decision.reason,
                "remote_case_root": policy.remote_case_root,
            })

        client = _get_client(ssh_alias)
        ec, stdout, stderr = client.execute(
            command,
            cwd=decision.normalized_cwd,
            timeout=max(1, min(int(timeout), 1800)),
        )
        return _json_response({
            "status": "ok" if ec == 0 else "failed",
            "exit_code": ec,
            "stdout": stdout[-10000:] if stdout else "",
            "stderr": stderr[-5000:] if stderr else "",
            "project_id": project_id,
            "case_id": case_id,
            "remote_case_root": policy.remote_case_root,
            "cwd": decision.normalized_cwd,
            "purpose": purpose,
        })
    except Exception as exc:
        return _error(exc)


@tool(name="list_remote_files", show_result=True)
def _handle_list_remote_files(
    project_id: str,
    case_id: str,
    pattern: str = "*",
    cwd: str = ".",
    max_results: int = 200,
    ssh_alias: str = "",
) -> str:
    """列出远程 case 目录内文件。"""
    command = (
        "find . -type f -name "
        + shlex.quote(pattern or "*")
        + f" | sort | head -n {max(1, min(int(max_results), 1000))}"
    )
    return _handle_limited_ssh_execute.entrypoint(
        project_id=project_id,
        case_id=case_id,
        command=command,
        cwd=cwd,
        timeout=120,
        purpose="list_remote_files",
        ssh_alias=ssh_alias,
    )


@tool(name="upload_file", show_result=True)
def _handle_upload_file(
    project_id: str,
    case_id: str,
    local_relative_path: str,
    remote_relative_path: str,
    ssh_alias: str = "",
) -> str:
    """上传本地 case 目录内文件到远程 case 目录内。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        local_path = _safe_local_path(project_id, case_id, local_relative_path)
        if not local_path.is_file():
            raise FileNotFoundError(f"本地文件不存在: {local_path}")
        policy = _policy(project_id, case_id)
        remote_path = policy.resolve_under_case_root(remote_relative_path)
        if remote_path is None:
            return _json_response({"status": "rejected", "reason": "remote path outside case root"})
        client = _get_client(ssh_alias)
        parent = str(PurePosixPath(remote_path).parent)
        client.execute("mkdir -p " + shlex.quote(parent), cwd=policy.remote_case_root, timeout=60)
        ok = client.upload_file(local_path, remote_path)
        return _json_response({
            "status": "ok" if ok else "failed",
            "project_id": project_id,
            "case_id": case_id,
            "local_path": str(local_path),
            "remote_path": remote_path,
        })
    except Exception as exc:
        return _error(exc)


@tool(name="download_file", show_result=True)
def _handle_download_file(
    project_id: str,
    case_id: str,
    remote_relative_path: str,
    local_relative_path: str,
    artifact_id: str = "",
    artifact_type: str = "remote_file",
    ssh_alias: str = "",
) -> str:
    """从远程 case 目录下载文件到本地 case 目录，可选登记 artifact。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if artifact_id:
            _validate_id(artifact_id, "artifact_id")
        policy = _policy(project_id, case_id)
        remote_path = policy.resolve_under_case_root(remote_relative_path)
        if remote_path is None:
            return _json_response({"status": "rejected", "reason": "remote path outside case root"})
        local_path = _safe_local_path(project_id, case_id, local_relative_path)
        client = _get_client(ssh_alias)
        ok = client.download_file(remote_path, local_path)
        artifact = None
        if ok and artifact_id:
            artifact_obj = Artifact(
                artifact_id=artifact_id,
                artifact_type=artifact_type,
                case_id=case_id,
                project_id=project_id,
                path=str(local_path),
                provenance={"remote_path": remote_path},
            )
            ArtifactManager.register_artifact(project_id, case_id, artifact_obj)
            artifact = artifact_obj.to_dict()
        return _json_response({
            "status": "ok" if ok else "failed",
            "project_id": project_id,
            "case_id": case_id,
            "remote_path": remote_path,
            "local_path": str(local_path),
            "artifact": artifact,
        })
    except Exception as exc:
        return _error(exc)


@tool(name="delete_remote_files", show_result=True)
def _handle_delete_remote_files(
    project_id: str,
    case_id: str,
    pattern: str,
    cwd: str = ".",
    dry_run: bool = True,
    ssh_alias: str = "",
) -> str:
    """删除远程 case 目录内匹配文件。

    默认 dry_run=true，只返回将删除的文件。真正删除必须显式 dry_run=false。
    """
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if not pattern or "/" in pattern or "\\" in pattern:
            raise ValueError("pattern 只能是文件名通配符，不能包含路径分隔符")
        policy = _policy(project_id, case_id)
        remote_cwd = policy.resolve_under_case_root(cwd)
        if remote_cwd is None:
            return _json_response({"status": "rejected", "reason": "cwd is outside case root"})
        client = _get_client(ssh_alias)
        list_cmd = "find . -type f -name " + shlex.quote(pattern) + " | sort"
        ec, stdout, stderr = client.execute(list_cmd, cwd=remote_cwd, timeout=120)
        files = [line.strip() for line in stdout.splitlines() if line.strip()]
        if dry_run or ec != 0:
            return _json_response({
                "status": "ok" if ec == 0 else "failed",
                "dry_run": True,
                "matched_files": files,
                "stderr": stderr,
                "cwd": remote_cwd,
            })
        delete_cmd = "find . -type f -name " + shlex.quote(pattern) + " -delete"
        dec = policy.validate(delete_cmd.replace(" -delete", ""), cwd)
        if not dec.allowed:
            return _json_response({"status": "rejected", "reason": dec.reason})
        ec2, out2, err2 = client.execute(delete_cmd, cwd=remote_cwd, timeout=300)
        return _json_response({
            "status": "ok" if ec2 == 0 else "failed",
            "dry_run": False,
            "deleted_count": len(files) if ec2 == 0 else 0,
            "matched_files": files,
            "stdout": out2,
            "stderr": err2,
            "cwd": remote_cwd,
        })
    except Exception as exc:
        return _error(exc)


REMOTE_CONTROL_TOOLS = [
    _handle_remote_connection_status,
    _handle_check_remote_env,
    _handle_limited_ssh_execute,
    _handle_list_remote_files,
    _handle_upload_file,
    _handle_download_file,
    _handle_delete_remote_files,
]
