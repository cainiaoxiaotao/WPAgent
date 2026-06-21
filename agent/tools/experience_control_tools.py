"""高层经验沉淀控制工具。"""

from __future__ import annotations

import json
import re
from typing import Any

from agno.tools import tool

from app.capabilities.experience_and_evolution import ExperienceEvolutionEngine


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def _json_response(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _validate_id(value: str, field_name: str) -> None:
    if not value or not _SAFE_ID.match(value):
        raise ValueError(f"{field_name} 只能包含字母、数字、下划线、连字符和点，且长度不超过 128")


@tool(name="extract_experience_candidates", show_result=True)
def _handle_extract_experience_candidates(
    project_id: str,
    case_id: str,
    extraction_id: str = "",
) -> str:
    """从 case artifacts 和 issue registry 中提取待评测经验候选，不自动发布。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if extraction_id:
            _validate_id(extraction_id, "extraction_id")
        return _json_response(ExperienceEvolutionEngine.extract_candidates(
            project_id=project_id,
            case_id=case_id,
            extraction_id=extraction_id or None,
        ))
    except Exception as exc:
        return _json_response({"status": "error", "error": str(exc), "error_type": exc.__class__.__name__})


EXPERIENCE_CONTROL_TOOLS = [_handle_extract_experience_candidates]
