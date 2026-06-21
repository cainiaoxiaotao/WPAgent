"""高层 WRF 控制工具。

这些工具是 LLM 可见的薄 facade。WRF 的配置生成、校验和运行登记逻辑
由 app.capabilities.wrf_control.WrfControlEngine 执行。
"""

from __future__ import annotations

import json
import re
from typing import Any

from agno.tools import tool

from app.capabilities.wrf_control import WrfControlEngine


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


@tool(name="generate_namelist", show_result=True)
def _handle_generate_namelist(
    project_id: str,
    case_id: str,
    config_json: str = "",
    artifact_id: str = "",
    version: str = "v1",
) -> str:
    """生成 WRF namelist artifact。

    Args:
        project_id: 项目 ID。
        case_id: case ID。
        config_json: 可选 JSON object，用于覆盖 case metadata 推导出的配置。
        artifact_id: 可选 artifact ID；不填则自动生成。
        version: 配置版本目录名，默认 v1。
    """
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if artifact_id:
            _validate_id(artifact_id, "artifact_id")
        _validate_id(version, "version")
        result = WrfControlEngine.generate_namelist(
            project_id=project_id,
            case_id=case_id,
            config=_parse_json_object(config_json, "config_json"),
            artifact_id=artifact_id or None,
            version=version,
        )
        return _json_response(result)
    except Exception as exc:
        return _error(exc)


@tool(name="validate_namelist", show_result=True)
def _handle_validate_namelist(
    project_id: str,
    case_id: str,
    namelist_artifact_id: str = "",
    validation_artifact_id: str = "",
) -> str:
    """校验已生成的 WRF namelist artifact，生成 validation artifact。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if namelist_artifact_id:
            _validate_id(namelist_artifact_id, "namelist_artifact_id")
        if validation_artifact_id:
            _validate_id(validation_artifact_id, "validation_artifact_id")
        result = WrfControlEngine.validate_namelist(
            project_id=project_id,
            case_id=case_id,
            namelist_artifact_id=namelist_artifact_id or None,
            validation_artifact_id=validation_artifact_id or None,
        )
        return _json_response(result)
    except Exception as exc:
        return _error(exc)


@tool(name="run_wrf", show_result=True)
def _handle_run_wrf(
    project_id: str,
    case_id: str,
    namelist_artifact_id: str = "",
    validation_artifact_id: str = "",
    run_id: str = "",
    submit: bool = False,
    scheduler: str = "manual",
) -> str:
    """准备并登记一次 WRF 运行。

    默认 submit=false，只创建 run manifest 和 job 登记，不实际提交远程作业。
    后续真实提交应由 wrf-execution 的受控 submit 流程完成。
    """
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if namelist_artifact_id:
            _validate_id(namelist_artifact_id, "namelist_artifact_id")
        if validation_artifact_id:
            _validate_id(validation_artifact_id, "validation_artifact_id")
        if run_id:
            _validate_id(run_id, "run_id")
        result = WrfControlEngine.run_wrf(
            project_id=project_id,
            case_id=case_id,
            namelist_artifact_id=namelist_artifact_id or None,
            validation_artifact_id=validation_artifact_id or None,
            run_id=run_id or None,
            submit=submit,
            scheduler=scheduler,
        )
        return _json_response(result)
    except Exception as exc:
        return _error(exc)


@tool(name="check_wrf_job", show_result=True)
def _handle_check_wrf_job(
    project_id: str,
    case_id: str,
    job_id: str = "",
) -> str:
    """检查 WRF job 状态，并登记 monitoring artifact。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if job_id:
            _validate_id(job_id, "job_id")
        result = WrfControlEngine.check_job(
            project_id=project_id,
            case_id=case_id,
            job_id=job_id or None,
        )
        return _json_response(result)
    except Exception as exc:
        return _error(exc)


@tool(name="collect_wrf_outputs", show_result=True)
def _handle_collect_wrf_outputs(
    project_id: str,
    case_id: str,
    job_id: str = "",
    session_id: str = "",
    cleanup_remote_large_files: bool = True,
) -> str:
    """收集已完成 WRF run 的输出并登记 artifact。

    本工具负责本地归档和 manifest/report 生成。真实远程下载和删除应通过
    remote_control 受控执行后，再由本工具登记本地文件。
    """
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if job_id:
            _validate_id(job_id, "job_id")
        if session_id:
            _validate_id(session_id, "session_id")
        result = WrfControlEngine.collect_outputs(
            project_id=project_id,
            case_id=case_id,
            job_id=job_id or None,
            session_id=session_id or None,
            cleanup_remote_large_files=cleanup_remote_large_files,
        )
        return _json_response(result)
    except Exception as exc:
        return _error(exc)


@tool(name="validate_wrf_output", show_result=True)
def _handle_validate_wrf_output(
    project_id: str,
    case_id: str,
    wrfout_artifact_ids_json: str = "",
    reference_artifact_ids_json: str = "",
    require_l3: bool = True,
    validation_artifact_id: str = "",
) -> str:
    """执行 WRF 输出 L1/L2/L3 gate 验证，并登记 validation artifact。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if validation_artifact_id:
            _validate_id(validation_artifact_id, "validation_artifact_id")
        wrfout_ids = [str(item) for item in _parse_json_list(wrfout_artifact_ids_json, "wrfout_artifact_ids_json")]
        ref_ids = [str(item) for item in _parse_json_list(reference_artifact_ids_json, "reference_artifact_ids_json")]
        for artifact_id in wrfout_ids + ref_ids:
            _validate_id(artifact_id, "artifact_id")
        result = WrfControlEngine.validate_output(
            project_id=project_id,
            case_id=case_id,
            wrfout_artifact_ids=wrfout_ids or None,
            reference_artifact_ids=ref_ids or None,
            require_l3=require_l3,
            validation_artifact_id=validation_artifact_id or None,
        )
        return _json_response(result)
    except Exception as exc:
        return _error(exc)


@tool(name="diagnose_wrf_failure", show_result=True)
def _handle_diagnose_wrf_failure(
    project_id: str,
    case_id: str,
    failure_source: str = "",
    error_summary_json: str = "",
    diagnosis_artifact_id: str = "",
) -> str:
    """诊断 WRF 生命周期中的失败，并生成 diagnosis artifact 和 issue candidate。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if diagnosis_artifact_id:
            _validate_id(diagnosis_artifact_id, "diagnosis_artifact_id")
        result = WrfControlEngine.diagnose_failure(
            project_id=project_id,
            case_id=case_id,
            failure_source=failure_source or None,
            error_summary=_parse_json_object(error_summary_json, "error_summary_json"),
            diagnosis_artifact_id=diagnosis_artifact_id or None,
        )
        return _json_response(result)
    except Exception as exc:
        return _error(exc)


@tool(name="prepare_wrf_retry", show_result=True)
def _handle_prepare_wrf_retry(
    project_id: str,
    case_id: str,
    diagnosis_artifact_id: str = "",
    retry_id: str = "",
    user_confirmed: bool = False,
    max_attempts: int = 3,
) -> str:
    """根据 diagnosis artifact 生成受控 WRF retry plan。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if diagnosis_artifact_id:
            _validate_id(diagnosis_artifact_id, "diagnosis_artifact_id")
        if retry_id:
            _validate_id(retry_id, "retry_id")
        result = WrfControlEngine.prepare_retry(
            project_id=project_id,
            case_id=case_id,
            diagnosis_artifact_id=diagnosis_artifact_id or None,
            retry_id=retry_id or None,
            user_confirmed=user_confirmed,
            max_attempts=max(1, int(max_attempts)),
        )
        return _json_response(result)
    except Exception as exc:
        return _error(exc)


WRF_CONTROL_TOOLS = [
    _handle_generate_namelist,
    _handle_validate_namelist,
    _handle_run_wrf,
    _handle_check_wrf_job,
    _handle_collect_wrf_outputs,
    _handle_validate_wrf_output,
    _handle_diagnose_wrf_failure,
    _handle_prepare_wrf_retry,
]
