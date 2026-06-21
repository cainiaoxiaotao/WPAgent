"""高层 PALM 控制工具。"""

from __future__ import annotations

import json
import re
from typing import Any

from agno.tools import tool

from app.capabilities.palm_control import PalmControlEngine


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def _json_response(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _error(exc: Exception) -> str:
    return _json_response({"status": "error", "error": str(exc), "error_type": exc.__class__.__name__})


def _validate_id(value: str, field_name: str) -> None:
    if not value or not _SAFE_ID.match(value):
        raise ValueError(f"{field_name} 只能包含字母、数字、下划线、连字符和点，且长度不超过 128")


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


def _parse_json_list(raw: str, field_name: str) -> list[Any]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{field_name} 不是合法 JSON: {exc}") from exc
    if not isinstance(parsed, list):
        raise ValueError(f"{field_name} 必须是 JSON array")
    return parsed


@tool(name="generate_palm_drivers", show_result=True)
def _handle_generate_palm_drivers(
    project_id: str,
    case_id: str,
    backend: str = "palmpy_wrf4palm",
    config_json: str = "",
    artifact_id: str = "",
    version: str = "v1",
) -> str:
    """生成 PALM driver bundle，支持 backend registry。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if artifact_id:
            _validate_id(artifact_id, "artifact_id")
        _validate_id(version, "version")
        return _json_response(PalmControlEngine.generate_drivers(
            project_id=project_id,
            case_id=case_id,
            backend=backend,
            config=_parse_json_object(config_json, "config_json"),
            artifact_id=artifact_id or None,
            version=version,
        ))
    except Exception as exc:
        return _error(exc)


@tool(name="generate_palm_namelist", show_result=True)
def _handle_generate_palm_namelist(
    project_id: str,
    case_id: str,
    config_json: str = "",
    artifact_id: str = "",
    version: str = "v1",
) -> str:
    """生成 PALM namelist artifact。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if artifact_id:
            _validate_id(artifact_id, "artifact_id")
        _validate_id(version, "version")
        return _json_response(PalmControlEngine.generate_namelist(
            project_id=project_id,
            case_id=case_id,
            config=_parse_json_object(config_json, "config_json"),
            artifact_id=artifact_id or None,
            version=version,
        ))
    except Exception as exc:
        return _error(exc)


@tool(name="validate_palm_namelist", show_result=True)
def _handle_validate_palm_namelist(
    project_id: str,
    case_id: str,
    namelist_artifact_id: str = "",
    validation_artifact_id: str = "",
) -> str:
    """校验 PALM namelist、static driver 和 dynamic driver 的运行前条件。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if namelist_artifact_id:
            _validate_id(namelist_artifact_id, "namelist_artifact_id")
        if validation_artifact_id:
            _validate_id(validation_artifact_id, "validation_artifact_id")
        return _json_response(PalmControlEngine.validate_namelist(
            project_id=project_id,
            case_id=case_id,
            namelist_artifact_id=namelist_artifact_id or None,
            validation_artifact_id=validation_artifact_id or None,
        ))
    except Exception as exc:
        return _error(exc)


@tool(name="run_palm", show_result=True)
def _handle_run_palm(
    project_id: str,
    case_id: str,
    namelist_artifact_id: str = "",
    validation_artifact_id: str = "",
    run_id: str = "",
    submit: bool = False,
    scheduler: str = "manual",
) -> str:
    """准备并登记一次 PALM 运行。当前实现不会实际提交远程作业。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if namelist_artifact_id:
            _validate_id(namelist_artifact_id, "namelist_artifact_id")
        if validation_artifact_id:
            _validate_id(validation_artifact_id, "validation_artifact_id")
        if run_id:
            _validate_id(run_id, "run_id")
        return _json_response(PalmControlEngine.run_palm(
            project_id=project_id,
            case_id=case_id,
            namelist_artifact_id=namelist_artifact_id or None,
            validation_artifact_id=validation_artifact_id or None,
            run_id=run_id or None,
            submit=submit,
            scheduler=scheduler,
        ))
    except Exception as exc:
        return _error(exc)


@tool(name="check_palm_job", show_result=True)
def _handle_check_palm_job(project_id: str, case_id: str, job_id: str = "") -> str:
    """检查 PALM job 状态，并登记 monitoring artifact。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if job_id:
            _validate_id(job_id, "job_id")
        return _json_response(PalmControlEngine.check_job(project_id, case_id, job_id or None))
    except Exception as exc:
        return _error(exc)


@tool(name="collect_palm_outputs", show_result=True)
def _handle_collect_palm_outputs(
    project_id: str,
    case_id: str,
    job_id: str = "",
    session_id: str = "",
    cleanup_remote_large_files: bool = True,
) -> str:
    """收集已完成 PALM run 的输出并登记 artifact。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if job_id:
            _validate_id(job_id, "job_id")
        if session_id:
            _validate_id(session_id, "session_id")
        return _json_response(PalmControlEngine.collect_outputs(
            project_id=project_id,
            case_id=case_id,
            job_id=job_id or None,
            session_id=session_id or None,
            cleanup_remote_large_files=cleanup_remote_large_files,
        ))
    except Exception as exc:
        return _error(exc)


@tool(name="validate_palm_output", show_result=True)
def _handle_validate_palm_output(
    project_id: str,
    case_id: str,
    output_artifact_ids_json: str = "",
    validation_artifact_id: str = "",
) -> str:
    """执行 PALM 输出完整性和基础合理性验证。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if validation_artifact_id:
            _validate_id(validation_artifact_id, "validation_artifact_id")
        ids = [str(item) for item in _parse_json_list(output_artifact_ids_json, "output_artifact_ids_json")]
        for artifact_id in ids:
            _validate_id(artifact_id, "artifact_id")
        return _json_response(PalmControlEngine.validate_output(
            project_id=project_id,
            case_id=case_id,
            output_artifact_ids=ids or None,
            validation_artifact_id=validation_artifact_id or None,
        ))
    except Exception as exc:
        return _error(exc)


@tool(name="diagnose_palm_failure", show_result=True)
def _handle_diagnose_palm_failure(
    project_id: str,
    case_id: str,
    failure_source: str = "",
    error_summary_json: str = "",
    diagnosis_artifact_id: str = "",
) -> str:
    """诊断 PALM 生命周期中的失败，并生成 diagnosis artifact。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if diagnosis_artifact_id:
            _validate_id(diagnosis_artifact_id, "diagnosis_artifact_id")
        return _json_response(PalmControlEngine.diagnose_failure(
            project_id=project_id,
            case_id=case_id,
            failure_source=failure_source or None,
            error_summary=_parse_json_object(error_summary_json, "error_summary_json"),
            diagnosis_artifact_id=diagnosis_artifact_id or None,
        ))
    except Exception as exc:
        return _error(exc)


@tool(name="prepare_palm_retry", show_result=True)
def _handle_prepare_palm_retry(
    project_id: str,
    case_id: str,
    diagnosis_artifact_id: str = "",
    retry_id: str = "",
    user_confirmed: bool = False,
    max_attempts: int = 3,
) -> str:
    """根据 diagnosis artifact 生成受控 PALM retry plan。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if diagnosis_artifact_id:
            _validate_id(diagnosis_artifact_id, "diagnosis_artifact_id")
        if retry_id:
            _validate_id(retry_id, "retry_id")
        return _json_response(PalmControlEngine.prepare_retry(
            project_id=project_id,
            case_id=case_id,
            diagnosis_artifact_id=diagnosis_artifact_id or None,
            retry_id=retry_id or None,
            user_confirmed=user_confirmed,
            max_attempts=max(1, int(max_attempts)),
        ))
    except Exception as exc:
        return _error(exc)


PALM_CONTROL_TOOLS = [
    _handle_generate_palm_drivers,
    _handle_generate_palm_namelist,
    _handle_validate_palm_namelist,
    _handle_run_palm,
    _handle_check_palm_job,
    _handle_collect_palm_outputs,
    _handle_validate_palm_output,
    _handle_diagnose_palm_failure,
    _handle_prepare_palm_retry,
]
