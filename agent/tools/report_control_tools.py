"""高层报告控制工具。"""

from __future__ import annotations

import json
import re
from typing import Any

from agno.tools import tool

from app.capabilities.visualization_and_reporting import VisualizationReportingEngine


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def _json_response(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _validate_id(value: str, field_name: str) -> None:
    if not value or not _SAFE_ID.match(value):
        raise ValueError(f"{field_name} 只能包含字母、数字、下划线、连字符和点，且长度不超过 128")


def _parse_json_list(raw: str, field_name: str) -> list[Any]:
    if not raw:
        return []
    parsed = json.loads(raw)
    if not isinstance(parsed, list):
        raise ValueError(f"{field_name} 必须是 JSON array")
    return parsed


@tool(name="generate_simulation_report", show_result=True)
def _handle_generate_simulation_report(
    project_id: str,
    case_id: str,
    output_artifact_ids_json: str = "",
    report_id: str = "",
) -> str:
    """基于已验证输出生成可追踪 Markdown 报告 artifact。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if report_id:
            _validate_id(report_id, "report_id")
        output_ids = [str(item) for item in _parse_json_list(output_artifact_ids_json, "output_artifact_ids_json")]
        for artifact_id in output_ids:
            _validate_id(artifact_id, "artifact_id")
        return _json_response(VisualizationReportingEngine.generate_report(
            project_id=project_id,
            case_id=case_id,
            output_artifact_ids=output_ids or None,
            report_id=report_id or None,
        ))
    except Exception as exc:
        return _json_response({"status": "error", "error": str(exc), "error_type": exc.__class__.__name__})


REPORT_CONTROL_TOOLS = [_handle_generate_simulation_report]
