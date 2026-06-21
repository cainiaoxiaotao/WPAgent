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


WRF_CONTROL_TOOLS = [
    _handle_generate_namelist,
    _handle_validate_namelist,
    _handle_run_wrf,
]
