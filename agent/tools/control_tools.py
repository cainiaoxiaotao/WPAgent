"""高层控制工具 — case / artifact / simulation status。

这些工具是 LLM 可见的薄 facade，只负责参数解析、基本校验和结果格式化。
实际状态读写由 app.common 的 Manager 负责。
"""

from __future__ import annotations

import json
import re
from typing import Any

from agno.tools import tool

from app.common.artifact import ArtifactManager
from app.common.case import CaseManager
from app.common.context import RuntimeContextManager
from app.common.event_bus import EventBus
from app.common.job import JobManager
from app.common.models import Artifact
from app.common.plan import PlanManager
from app.common.project import ProjectManager


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def _json_response(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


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


def _validate_id(value: str, field_name: str) -> None:
    if not value or not _SAFE_ID.match(value):
        raise ValueError(
            f"{field_name} 只能包含字母、数字、下划线、连字符和点，且长度不超过 128"
        )


def _error(exc: Exception) -> str:
    return _json_response({
        "status": "error",
        "error": str(exc),
        "error_type": exc.__class__.__name__,
    })


@tool(name="create_case", show_result=True)
def _handle_create_case(
    project_id: str,
    case_id: str,
    metadata_json: str = "",
) -> str:
    """创建或获取一个模拟 case，并初始化标准目录结构。

    Args:
        project_id: 项目 ID，是最高层隔离边界。
        case_id: 模拟案例 ID。
        metadata_json: 可选 JSON object，记录目标区域、目标时间、用户说明等元数据。
    """
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        metadata = _parse_json_object(metadata_json, "metadata_json")
        ProjectManager.create_project(project_id)
        case = CaseManager.create_case(project_id, case_id, metadata)
        context = RuntimeContextManager.set_active_case(project_id, case_id)
        EventBus.emit(
            "case.created",
            {"case": case.to_dict()},
            project_id=project_id,
            case_id=case_id,
        )
        return _json_response({
            "status": "ok",
            "case": case.to_dict(),
            "runtime_context": context,
        })
    except Exception as exc:
        return _error(exc)


@tool(name="get_case_info", show_result=True)
def _handle_get_case_info(project_id: str, case_id: str) -> str:
    """读取一个 case 的基础状态和元数据。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        case = CaseManager.get_case(project_id, case_id)
        if case is None:
            return _json_response({"status": "not_found", "case": None})
        return _json_response({"status": "ok", "case": case.to_dict()})
    except Exception as exc:
        return _error(exc)


@tool(name="list_cases", show_result=True)
def _handle_list_cases(project_id: str) -> str:
    """列出项目下所有 case。"""
    try:
        _validate_id(project_id, "project_id")
        return _json_response({
            "status": "ok",
            "project_id": project_id,
            "case_ids": CaseManager.list_cases(project_id),
        })
    except Exception as exc:
        return _error(exc)


@tool(name="set_active_case", show_result=True)
def _handle_set_active_case(project_id: str, case_id: str) -> str:
    """设置 project 当前 active case。后续工具可据此恢复任务上下文。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        case = CaseManager.get_case(project_id, case_id)
        if case is None:
            return _json_response({"status": "not_found", "case": None})
        context = RuntimeContextManager.set_active_case(project_id, case_id)
        EventBus.emit(
            "case.activated",
            {"case_id": case_id},
            project_id=project_id,
            case_id=case_id,
        )
        return _json_response({"status": "ok", "runtime_context": context})
    except Exception as exc:
        return _error(exc)


@tool(name="get_active_case", show_result=True)
def _handle_get_active_case(project_id: str) -> str:
    """读取 project 当前 active case。"""
    try:
        _validate_id(project_id, "project_id")
        context = RuntimeContextManager.get_context(project_id)
        case = None
        case_id = context.get("active_case_id")
        if case_id:
            loaded = CaseManager.get_case(project_id, str(case_id))
            case = loaded.to_dict() if loaded else None
        return _json_response({
            "status": "ok",
            "runtime_context": context,
            "case": case,
        })
    except Exception as exc:
        return _error(exc)


@tool(name="update_case_status", show_result=True)
def _handle_update_case_status(
    project_id: str,
    case_id: str,
    status: str,
    metadata_json: str = "",
) -> str:
    """更新 case 状态，可附带合并 metadata。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        updates: dict[str, Any] = {"status": status}
        metadata = _parse_json_object(metadata_json, "metadata_json")
        if metadata:
            updates["metadata"] = metadata
        case = CaseManager.update_case_state(project_id, case_id, updates)
        if case is None:
            return _json_response({"status": "not_found", "case": None})
        EventBus.emit(
            "case.status_updated",
            {"case_id": case_id, "status": status, "metadata": metadata},
            project_id=project_id,
            case_id=case_id,
        )
        return _json_response({"status": "ok", "case": case.to_dict()})
    except Exception as exc:
        return _error(exc)


@tool(name="register_artifact", show_result=True)
def _handle_register_artifact(
    project_id: str,
    case_id: str,
    artifact_id: str,
    artifact_type: str,
    path: str,
    status: str = "registered",
    contract_version: str = "",
    checksum: str = "",
    provenance_json: str = "",
    metadata_json: str = "",
) -> str:
    """登记一个 case 产物。

    path 必须指向本地 case 目录内的文件；后续 verify_artifact 会强制校验边界。
    """
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        _validate_id(artifact_id, "artifact_id")
        provenance = _parse_json_object(provenance_json, "provenance_json")
        metadata = _parse_json_object(metadata_json, "metadata_json")
        artifact = Artifact(
            artifact_id=artifact_id,
            artifact_type=artifact_type,
            case_id=case_id,
            project_id=project_id,
            path=path,
            status=status,
            contract_version=contract_version or None,
            checksum=checksum or None,
            provenance=provenance,
            metadata=metadata,
        )
        ArtifactManager.register_artifact(project_id, case_id, artifact)
        EventBus.emit(
            "artifact.registered",
            {"artifact": artifact.to_dict()},
            project_id=project_id,
            case_id=case_id,
        )
        return _json_response({"status": "ok", "artifact": artifact.to_dict()})
    except Exception as exc:
        return _error(exc)


@tool(name="get_artifact", show_result=True)
def _handle_get_artifact(project_id: str, case_id: str, artifact_id: str) -> str:
    """读取单个 artifact 的注册信息。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        _validate_id(artifact_id, "artifact_id")
        artifact = ArtifactManager.get_artifact(project_id, case_id, artifact_id)
        if artifact is None:
            return _json_response({"status": "not_found", "artifact": None})
        return _json_response({"status": "ok", "artifact": artifact.to_dict()})
    except Exception as exc:
        return _error(exc)


@tool(name="list_artifacts", show_result=True)
def _handle_list_artifacts(
    project_id: str,
    case_id: str,
    artifact_type: str = "",
) -> str:
    """列出 case 下已登记的 artifact，可按 artifact_type 过滤。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        artifacts = ArtifactManager.list_artifacts(
            project_id,
            case_id,
            artifact_type=artifact_type or None,
        )
        return _json_response({
            "status": "ok",
            "artifacts": [artifact.to_dict() for artifact in artifacts],
            "count": len(artifacts),
        })
    except Exception as exc:
        return _error(exc)


@tool(name="verify_artifact", show_result=True)
def _handle_verify_artifact(project_id: str, case_id: str, artifact_id: str) -> str:
    """验证 artifact 是否存在且位于 case 根目录内。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        _validate_id(artifact_id, "artifact_id")
        result = ArtifactManager.verify_artifact(project_id, case_id, artifact_id)
        return _json_response({"status": "ok", "verification": result})
    except Exception as exc:
        return _error(exc)


@tool(name="get_case_status", show_result=True)
def _handle_get_case_status(project_id: str, case_id: str) -> str:
    """返回 case 的综合状态：case、active plan、jobs、artifacts、events。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        case = CaseManager.get_case(project_id, case_id)
        if case is None:
            return _json_response({"status": "not_found", "case": None})
        active_plan = PlanManager.get_active_plan(project_id, case_id)
        jobs = JobManager.list_jobs(project_id, case_id)
        artifacts = ArtifactManager.list_artifacts(project_id, case_id)
        events = EventBus.list_events(project_id, case_id)
        return _json_response({
            "status": "ok",
            "case": case.to_dict(),
            "active_plan": active_plan.to_dict() if active_plan else None,
            "job_count": len(jobs),
            "jobs": [job.to_dict() for job in jobs],
            "artifact_count": len(artifacts),
            "artifacts": [artifact.to_dict() for artifact in artifacts],
            "event_count": len(events),
            "recent_events": events[-10:],
        })
    except Exception as exc:
        return _error(exc)


@tool(name="get_workflow_status", show_result=True)
def _handle_get_workflow_status(project_id: str, case_id: str) -> str:
    """返回面向流程编排的轻量状态摘要。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        case = CaseManager.get_case(project_id, case_id)
        if case is None:
            return _json_response({"status": "not_found", "case": None})
        active_plan = PlanManager.get_active_plan(project_id, case_id)
        jobs = JobManager.list_jobs(project_id, case_id)
        artifacts = ArtifactManager.list_artifacts(project_id, case_id)
        artifact_types: dict[str, int] = {}
        for artifact in artifacts:
            artifact_types[artifact.artifact_type] = (
                artifact_types.get(artifact.artifact_type, 0) + 1
            )
        job_statuses: dict[str, int] = {}
        for job in jobs:
            job_statuses[job.status] = job_statuses.get(job.status, 0) + 1

        return _json_response({
            "status": "ok",
            "project_id": project_id,
            "case_id": case_id,
            "case_status": case.status,
            "current_stage": active_plan.current_stage if active_plan else None,
            "plan_status": active_plan.status if active_plan else None,
            "stage_statuses": [
                stage.to_dict() for stage in active_plan.stages
            ] if active_plan else [],
            "job_statuses": job_statuses,
            "artifact_types": artifact_types,
        })
    except Exception as exc:
        return _error(exc)


CASE_CONTROL_TOOLS = [
    _handle_create_case,
    _handle_get_case_info,
    _handle_list_cases,
    _handle_set_active_case,
    _handle_get_active_case,
    _handle_update_case_status,
]

ARTIFACT_CONTROL_TOOLS = [
    _handle_register_artifact,
    _handle_get_artifact,
    _handle_list_artifacts,
    _handle_verify_artifact,
]

SIMULATION_STATUS_TOOLS = [
    _handle_get_case_status,
    _handle_get_workflow_status,
]

CONTROL_TOOLS = (
    CASE_CONTROL_TOOLS
    + ARTIFACT_CONTROL_TOOLS
    + SIMULATION_STATUS_TOOLS
)
