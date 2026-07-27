"""受限远程控制工具。

保留 LLM 可用的 ssh_execute，但把它限制在当前 SimulationCase 的远程工作目录内，
并通过命令白名单控制可执行内容。SSH 连接由 SshSkillClient 全进程复用。
"""

from __future__ import annotations

from agent.output import info
import json
import re
import shlex
import time
from pathlib import Path, PurePosixPath
from typing import Any, Callable

import yaml
from agno.tools import tool

from app.capabilities.remote_access.policy import (
    RemoteCommandPolicy,
    build_remote_case_root,
)
from app.common.artifact import ArtifactManager
from app.common.models import Artifact
from app.common.state import StateManager


_V4_ROOT = Path(__file__).resolve().parents[3]
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_MANAGED_CONFIG_NAMES = (
    "palmpy.ini",
    "wrf4palm.ini",
    "palm_p3d",
    "namelist.input",
    "namelist.wps",
)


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


def _managed_config_mutation_error(command: str) -> str | None:
    """拒绝通过通用 SSH 工具创建或改写生命周期管理的配置文件。"""
    lowered = command.lower()
    matched_names = [name for name in _MANAGED_CONFIG_NAMES if name in lowered]
    if not matched_names:
        return None
    writes_with_redirect = ">" in command
    mutating_command = re.search(
        r"(?:^|[;&|]\s*)(?:tee|touch|truncate|cp|mv|install|"
        r"sed\s+-i|perl\s+-\S*i|python(?:3)?|bash|sh)\b",
        lowered,
    )
    if not writes_with_redirect and mutating_command is None:
        return None
    return (
        "ssh_execute 不得创建或修改受 ConfigVersion 管理的配置文件 "
        f"{matched_names}。请使用对应的 generate/save 工具创建新版本，"
        "通过校验并激活后再运行。SSH 仍可只读查看这些文件。"
    )


def _collect_remote_allowed_roots(config: dict[str, Any]) -> list[str]:
    """递归收集配置中声明的全部远程 POSIX 绝对路径。"""
    roots: list[str] = []

    def collect(value: Any) -> None:
        """遍历字典和列表，只把绝对 POSIX 路径加入允许根目录。"""
        if isinstance(value, dict):
            for child in value.values():
                collect(child)
            return
        if isinstance(value, (list, tuple)):
            for child in value:
                collect(child)
            return
        if not isinstance(value, str) or not value.startswith("/"):
            return
        normalized = str(PurePosixPath(value))
        if normalized != "/" and normalized not in roots:
            roots.append(normalized)

    collect(config)
    return roots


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
    allowed_roots = _collect_remote_allowed_roots(raw)
    normalized_workspace_root = str(PurePosixPath(str(workspace_root)))
    if normalized_workspace_root not in allowed_roots:
        allowed_roots.append(normalized_workspace_root)
    return {
        "ssh_alias": server_cfg.get("ssh_alias", "wrf-server"),
        "workspace_root": normalized_workspace_root.rstrip("/"),
        "wrf_home": wrf_cfg.get("home", ""),
        "allowed_roots": allowed_roots,
    }


def _get_client(ssh_alias: str = ""):
    from app.services.ssh_skill_client import get_shared_client

    cfg = _load_remote_config()
    configured_alias = cfg["ssh_alias"]
    if ssh_alias and ssh_alias != configured_alias:
        info(
            "[REMOTE] action=alias_override_ignored "
            f"requested={json.dumps(ssh_alias, ensure_ascii=False)} "
            f"using={json.dumps(configured_alias, ensure_ascii=False)}"
        )
    return get_shared_client(configured_alias)


def _policy(project_id: str, simulation_case_id: str) -> RemoteCommandPolicy:
    cfg = _load_remote_config()
    case_root = build_remote_case_root(
        cfg["workspace_root"],
        project_id,
        simulation_case_id,
    )
    return RemoteCommandPolicy(cfg["allowed_roots"], case_root)


def _safe_local_path(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    relative_path: str,
) -> Path:
    if not relative_path:
        raise ValueError("local_relative_path is required")
    base = StateManager._resolve(
        project_id,
        "conversations",
        conversation_id,
        "simulation_cases",
        simulation_case_id,
    )
    target = (base / relative_path).resolve()
    try:
        target.relative_to(base.resolve())
    except ValueError as exc:
        raise ValueError("local_relative_path escapes case root") from exc
    return target


def _format_bytes(size: int | float) -> str:
    """把字节数格式化为适合日志单行显示的短文本。"""
    value = float(max(size, 0))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{value:.0f}{unit}"
            return f"{value:.1f}{unit}"
        value /= 1024
    return f"{value:.1f}TB"


def _progress_bar(percent: float, width: int = 20) -> str:
    """生成固定宽度的文本进度条。"""
    safe_percent = min(100.0, max(0.0, percent))
    filled = int(round(width * safe_percent / 100.0))
    return "#" * filled + "-" * (width - filled)


def _make_transfer_logger(action: str, file_name: str) -> Callable[[int, int], None]:
    """创建 SFTP 进度回调，将传输进度按统一 [REMOTE] 格式写入日志。"""
    started_at = time.time()
    last_percent = -100.0
    last_emit = 0.0
    done_logged = False

    def log_progress(transferred: int, total: int) -> None:
        nonlocal last_percent, last_emit, done_logged
        if total <= 0:
            return
        now = time.time()
        percent = min(100.0, max(0.0, transferred / total * 100.0))
        is_done = transferred >= total or percent >= 100.0
        should_emit = (
            is_done
            or percent - last_percent >= 5.0
            or now - last_emit >= 2.0
        )
        if not should_emit or (is_done and done_logged):
            return

        elapsed = max(now - started_at, 0.001)
        speed = transferred / elapsed
        suffix = " done" if is_done else f" {_format_bytes(speed)}/s"
        info(
            f"[REMOTE] action={action} file={json.dumps(file_name, ensure_ascii=False)} "
            f"[{_progress_bar(percent)}] {percent:.1f}% "
            f"{_format_bytes(transferred)} / {_format_bytes(total)}{suffix}"
        )
        last_percent = percent
        last_emit = now
        done_logged = is_done

    return log_progress


@tool(name="remote_connection_status", show_result=True)
def _handle_remote_connection_status(ssh_alias: str = "") -> str:
    """查看 SSH 长连接状态。不会创建新命令执行任务。"""
    # info("[tool calling]: remote_connection_status")
    try:
        client = _get_client(ssh_alias)
        return _json_response({"status": "ok", "connection": client.status()})
    except Exception as exc:
        return _error(exc)


@tool(name="check_remote_env", show_result=True)
def _handle_check_remote_env() -> str:
    """检查远程 WRF 基础环境。内部复用 SSH 长连接。"""
    # info("[tool calling]: check_remote_env")
    try:
        from app.functions.check_remote_env import check_remote_env

        return _json_response({"status": "ok", "result": check_remote_env()})
    except Exception as exc:
        return _error(exc)


@tool(name="ssh_execute", show_result=True)
def _handle_limited_ssh_execute(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    command: str,
    cwd: str = ".",
    timeout: int = 300,
    purpose: str = "",
    ssh_alias: str = "",
) -> str:
    """在配置允许的远程目录内执行经过策略检查的 SSH 命令。

    命令依次经过黑白名单与字符串路径检查，最终权限由远程 SSH 用户决定。
    所有调用复用同一个 SSH 长连接。

    使用边界：
    - 只用于诊断、只读检查、查看日志、确认目录或当前运行目录内的受控清理。
    - 不得替代 run_wrf、collect_wrf_outputs、save_namelist_config、convert_radar_to_obs 等标准工具。
    - 不得在远程临时编写雷达转换脚本、生成 namelist 或手动拼接 WPS/WRF/PALM 主流程。
    - 如果命令会改变用户硬约束对应的执行目标，必须先获得用户确认。
    """
    # info("[tool calling]: ssh_execute")
    try:
        _validate_id(project_id, "project_id")
        _validate_id(conversation_id, "conversation_id")
        _validate_id(simulation_case_id, "simulation_case_id")
        managed_error = _managed_config_mutation_error(command)
        if managed_error:
            return _json_response({
                "status": "rejected",
                "reason": managed_error,
            })
        policy = _policy(project_id, simulation_case_id)
        decision = policy.validate(command, cwd)
        if not decision.allowed:
            return _json_response({
                "status": "rejected",
                "reason": decision.reason,
                "remote_case_root": policy.default_cwd,
            })

        client = _get_client(ssh_alias)
        client.ensure_directory(policy.default_cwd)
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
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "remote_case_root": policy.default_cwd,
            "cwd": decision.normalized_cwd,
            "purpose": purpose,
        })
    except Exception as exc:
        return _error(exc)


@tool(name="list_remote_files", show_result=True)
def _handle_list_remote_files(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    pattern: str = "*",
    cwd: str = ".",
    max_results: int = 200,
    ssh_alias: str = "",
) -> str:
    """列出配置允许的远程目录内文件。"""
    # info("[tool calling]: list_remote_files")
    command = (
        "find . -type f -name "
        + shlex.quote(pattern or "*")
        + f" | sort | head -n {max(1, min(int(max_results), 1000))}"
    )
    return _handle_limited_ssh_execute.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        command=command,
        cwd=cwd,
        timeout=120,
        purpose="list_remote_files",
        ssh_alias=ssh_alias,
    )


@tool(name="upload_file", show_result=True)
def _handle_upload_file(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    local_relative_path: str,
    remote_relative_path: str,
    ssh_alias: str = "",
) -> str:
    """上传本地 SimulationCase 目录内文件到远程 SimulationCase 目录内。"""
    # info("[tool calling]: upload_file")
    try:
        _validate_id(project_id, "project_id")
        _validate_id(conversation_id, "conversation_id")
        _validate_id(simulation_case_id, "simulation_case_id")
        local_path = _safe_local_path(
            project_id,
            conversation_id,
            simulation_case_id,
            local_relative_path,
        )
        if not local_path.is_file():
            raise FileNotFoundError(f"本地文件不存在: {local_path}")
        policy = _policy(project_id, simulation_case_id)
        remote_path = policy.resolve_allowed_path(remote_relative_path)
        if remote_path is None:
            return _json_response({"status": "rejected", "reason": "remote path outside case root"})
        client = _get_client(ssh_alias)
        parent = str(PurePosixPath(remote_path).parent)
        client.ensure_directory(policy.default_cwd)
        client.ensure_directory(parent)
        info(
            f"[REMOTE] action=upload status=start "
            f"file={json.dumps(local_path.name, ensure_ascii=False)} "
            f"local={json.dumps(str(local_path), ensure_ascii=False)} "
            f"remote={json.dumps(remote_path, ensure_ascii=False)}"
        )
        ok = client.upload_file(
            local_path,
            remote_path,
            progress_callback=_make_transfer_logger("upload", local_path.name),
        )
        return _json_response({
            "status": "ok" if ok else "failed",
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "local_path": str(local_path),
            "remote_path": remote_path,
        })
    except Exception as exc:
        return _error(exc)


@tool(name="download_file", show_result=True)
def _handle_download_file(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    remote_relative_path: str,
    local_relative_path: str,
    artifact_id: str = "",
    artifact_type: str = "remote_file",
    ssh_alias: str = "",
) -> str:
    """从远程 SimulationCase 目录下载文件到本地 SimulationCase 目录，可选登记 Artifact。

    remote_relative_path 会相对于远程 SimulationCase case root 解析，不是相对于
    WRF/PALM 软件运行目录。WRF 输出收集必须优先使用 collect_wrf_outputs。
    """
    # info("[tool calling]: download_file")
    try:
        _validate_id(project_id, "project_id")
        _validate_id(conversation_id, "conversation_id")
        _validate_id(simulation_case_id, "simulation_case_id")
        if artifact_id:
            _validate_id(artifact_id, "artifact_id")
        policy = _policy(project_id, simulation_case_id)
        remote_path = policy.resolve_allowed_path(remote_relative_path)
        if remote_path is None:
            return _json_response({"status": "rejected", "reason": "remote path outside case root"})
        local_path = _safe_local_path(
            project_id,
            conversation_id,
            simulation_case_id,
            local_relative_path,
        )
        client = _get_client(ssh_alias)
        remote_name = PurePosixPath(remote_path).name or local_path.name
        info(
            f"[REMOTE] action=download status=start "
            f"file={json.dumps(remote_name, ensure_ascii=False)} "
            f"remote={json.dumps(remote_path, ensure_ascii=False)} "
            f"local={json.dumps(str(local_path), ensure_ascii=False)}"
        )
        ok = client.download_file(
            remote_path,
            local_path,
            progress_callback=_make_transfer_logger("download", remote_name),
        )
        artifact = None
        if ok and artifact_id:
            artifact_obj = Artifact(
                artifact_id=artifact_id,
                project_id=project_id,
                conversation_id=conversation_id,
                simulation_case_id=simulation_case_id,
                name=artifact_id,
                artifact_type=artifact_type,
                locations=[{"kind": "local_file", "path": str(local_path)}],
                source={"tool": "download_file", "remote_path": remote_path},
            )
            ArtifactManager.register_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                artifact_obj,
            )
            artifact = artifact_obj.to_dict()
        return _json_response({
            "status": "ok" if ok else "failed",
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "remote_path": remote_path,
            "local_path": str(local_path),
            "artifact": artifact,
        })
    except Exception as exc:
        return _error(exc)


@tool(name="delete_remote_files", show_result=True)
def _handle_delete_remote_files(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    pattern: str,
    cwd: str = ".",
    dry_run: bool = True,
    ssh_alias: str = "",
) -> str:
    """删除远程 SimulationCase 目录内匹配文件。

    默认 dry_run=true，只返回将删除的文件。真正删除必须显式 dry_run=false。
    """
    # info("[tool calling]: delete_remote_files")
    try:
        _validate_id(project_id, "project_id")
        _validate_id(conversation_id, "conversation_id")
        _validate_id(simulation_case_id, "simulation_case_id")
        if not pattern or "/" in pattern or "\\" in pattern:
            raise ValueError("pattern 只能是文件名通配符，不能包含路径分隔符")
        policy = _policy(project_id, simulation_case_id)
        remote_cwd = policy.resolve_allowed_path(cwd)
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
