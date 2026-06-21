"""高层作业控制工具。"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from agno.tools import tool

from app.common.case import CaseManager
from app.common.event_bus import EventBus
from app.common.job import JobManager
from app.common.models import Job, RemoteJobRef
from app.common.project import ProjectManager


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_VALID_JOB_STATUSES = {
    "pending",
    "queued",
    "running",
    "completed",
    "failed",
    "cancelled",
    "unknown",
}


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


def _parse_json_object(raw: str, field_name: str) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{field_name} 不是合法 JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"{field_name} 必须是 JSON object")
    return parsed


def _next_job_id(job_type: str) -> str:
    safe_type = re.sub(r"[^A-Za-z0-9_.-]+", "_", job_type or "job").strip("_")
    return f"job_{safe_type}_{uuid.uuid4().hex[:8]}"


def _remote_ref_from_json(raw: str) -> RemoteJobRef | None:
    data = _parse_json_object(raw, "remote_ref_json")
    if not data:
        return None
    return RemoteJobRef.from_dict(data)


@tool(name="create_job", show_result=True)
def _handle_create_job(
    project_id: str,
    case_id: str,
    job_type: str,
    job_id: str = "",
    status: str = "pending",
    remote_ref_json: str = "",
    metadata_json: str = "",
) -> str:
    """创建并登记一个本地 job。

    Args:
        project_id: 项目 ID。
        case_id: case ID。
        job_type: 作业类型，如 wrf、palm、download、validation。
        job_id: 可选本地 job ID。
        status: 初始状态。
        remote_ref_json: 可选 RemoteJobRef JSON，包含 remote_id、ssh_alias、remote_dir。
        metadata_json: 可选元数据 JSON。
    """
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if job_id:
            _validate_id(job_id, "job_id")
        else:
            job_id = _next_job_id(job_type)
        if status not in _VALID_JOB_STATUSES:
            raise ValueError(f"非法 job status: {status}")

        ProjectManager.create_project(project_id)
        CaseManager.create_case(project_id, case_id)
        job = Job(
            job_id=job_id,
            case_id=case_id,
            project_id=project_id,
            job_type=job_type,
            status=status,
            remote_ref=_remote_ref_from_json(remote_ref_json),
            metadata=_parse_json_object(metadata_json, "metadata_json"),
        )
        JobManager.create_job(project_id, case_id, job)
        EventBus.emit(
            "job.created",
            {"job": job.to_dict()},
            project_id=project_id,
            case_id=case_id,
        )
        return _json_response({"status": "ok", "job": job.to_dict()})
    except Exception as exc:
        return _error(exc)


@tool(name="get_job_status", show_result=True)
def _handle_get_job_status(project_id: str, case_id: str, job_id: str) -> str:
    """读取单个 job 状态。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        _validate_id(job_id, "job_id")
        job = JobManager.get_job(project_id, case_id, job_id)
        if job is None:
            return _json_response({"status": "not_found", "job": None})
        return _json_response({"status": "ok", "job": job.to_dict()})
    except Exception as exc:
        return _error(exc)


@tool(name="list_jobs", show_result=True)
def _handle_list_jobs(project_id: str, case_id: str, status: str = "") -> str:
    """列出 case 下所有 job，可按状态过滤。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        jobs = JobManager.list_jobs(project_id, case_id, status=status or None)
        return _json_response({
            "status": "ok",
            "jobs": [job.to_dict() for job in jobs],
            "count": len(jobs),
        })
    except Exception as exc:
        return _error(exc)


@tool(name="update_job_status", show_result=True)
def _handle_update_job_status(
    project_id: str,
    case_id: str,
    job_id: str,
    status: str,
    updates_json: str = "",
) -> str:
    """更新本地 job 状态和附加字段。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        _validate_id(job_id, "job_id")
        if status not in _VALID_JOB_STATUSES:
            raise ValueError(f"非法 job status: {status}")
        job = JobManager.update_job_status(
            project_id,
            case_id,
            job_id,
            status,
            updates=_parse_json_object(updates_json, "updates_json"),
        )
        if job is None:
            return _json_response({"status": "not_found", "job": None})
        EventBus.emit(
            "job.status_updated",
            {"job_id": job_id, "status": status},
            project_id=project_id,
            case_id=case_id,
        )
        return _json_response({"status": "ok", "job": job.to_dict()})
    except Exception as exc:
        return _error(exc)


@tool(name="cancel_job", show_result=True)
def _handle_cancel_job(project_id: str, case_id: str, job_id: str, reason: str = "") -> str:
    """取消本地 job 登记。

    该工具只更新本地状态，不直接 kill 远程进程。远程取消应由受控远程工具实现。
    """
    return _handle_update_job_status.entrypoint(
        project_id=project_id,
        case_id=case_id,
        job_id=job_id,
        status="cancelled",
        updates_json=json.dumps({"metadata": {"cancel_reason": reason}}, ensure_ascii=False),
    )


JOB_CONTROL_TOOLS = [
    _handle_create_job,
    _handle_get_job_status,
    _handle_list_jobs,
    _handle_update_job_status,
    _handle_cancel_job,
]
