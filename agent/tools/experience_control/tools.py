"""高层经验沉淀控制工具。"""

from __future__ import annotations

from agent.output import info
import json
import re
from typing import Any

from agno.tools import tool

from agent.records.simulation_records import (
    list_artifacts,
    new_artifact_id,
    register_artifact,
)
from app.common.state import StateManager


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def _json_response(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _validate_id(value: str, field_name: str) -> None:
    if not value or not _SAFE_ID.match(value):
        raise ValueError(f"{field_name} 只能包含字母、数字、下划线、连字符和点，且长度不超过 128")


@tool(name="extract_experience_candidates", show_result=True)
def _handle_extract_experience_candidates(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str = "",
    extraction_id: str = "",
) -> str:
    """从 SimulationCase artifacts 中提取待评测经验候选，不自动发布。"""
    # info("[tool calling]: extract_experience_candidates")
    try:
        _validate_id(project_id, "project_id")
        _validate_id(conversation_id, "conversation_id")
        _validate_id(simulation_case_id, "simulation_case_id")
        if workflow_step_id:
            _validate_id(workflow_step_id, "workflow_step_id")
        if extraction_id:
            _validate_id(extraction_id, "extraction_id")

        resolved_extraction_id = extraction_id or new_artifact_id()
        artifacts = list_artifacts(project_id, conversation_id, simulation_case_id)
        candidates = []
        for index, artifact in enumerate(artifacts, start=1):
            if artifact.lifecycle_status in {"failed", "validated", "completed", "registered"}:
                candidates.append({
                    "candidate_id": f"{resolved_extraction_id}_{index:03d}",
                    "source_artifact_id": artifact.artifact_id,
                    "artifact_type": artifact.artifact_type,
                    "summary": artifact.description or artifact.name,
                    "status": "candidate",
                })

        out_dir = StateManager.ensure_dir(
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
            simulation_case_id,
            "artifacts",
            "experience",
            resolved_extraction_id,
        )
        out_path = out_dir / "experience_candidates.json"
        payload = {
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "workflow_step_id": workflow_step_id or None,
            "candidate_count": len(candidates),
            "candidates": candidates,
        }
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        artifact = register_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id=resolved_extraction_id,
            name="Experience candidates",
            description="Experience candidates extracted from simulation artifacts.",
            artifact_type="experience_candidates",
            workflow_step_id=workflow_step_id or None,
            locations=[{"kind": "local_file", "path": str(out_path)}],
            source={"tool": "extract_experience_candidates"},
            metadata={"candidate_count": len(candidates)},
        )
        return _json_response({
            "status": "ok",
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "artifact": artifact.to_dict(),
            "candidates": candidates,
        })
    except Exception as exc:
        return _json_response({"status": "error", "error": str(exc), "error_type": exc.__class__.__name__})


EXPERIENCE_CONTROL_TOOLS = [_handle_extract_experience_candidates]
