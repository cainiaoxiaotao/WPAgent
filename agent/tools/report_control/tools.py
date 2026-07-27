"""高层报告控制工具。"""

from __future__ import annotations

from agent.output import info
import json
import re
from typing import Any

from agno.tools import tool

from agent.records.simulation_records import (
    get_artifact,
    list_artifacts,
    new_artifact_id,
    register_artifact,
)
from agent.services.artifact_service import get_artifact_payload
from app.common.state import StateManager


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


def _markdown_lines_from_items(items: list[Any]) -> list[str]:
    """把图表或发现条目转成简洁 Markdown。"""
    lines: list[str] = []
    for index, item in enumerate(items, start=1):
        if isinstance(item, dict):
            title = item.get("title") or item.get("name") or f"Item {index}"
            path = item.get("path") or item.get("file") or item.get("figure") or ""
            description = item.get("description") or item.get("summary") or ""
            lines.append(f"{index}. {title}")
            if path:
                lines.append(f"   - path: `{path}`")
            if description:
                lines.append(f"   - description: {description}")
        else:
            lines.append(f"{index}. {item}")
    return lines


@tool(name="generate_simulation_report", show_result=True)
def _handle_generate_simulation_report(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    output_artifact_ids_json: str = "",
    workflow_step_id: str = "",
    report_id: str = "",
    title: str = "",
    summary_markdown: str = "",
    figure_artifact_ids_json: str = "",
    findings_json: str = "",
    limitations_markdown: str = "",
) -> str:
    """基于已验证输出和图表 Artifact 生成可追踪 Markdown 报告 Artifact。"""
    # info("[tool calling]: generate_simulation_report")
    try:
        _validate_id(project_id, "project_id")
        _validate_id(conversation_id, "conversation_id")
        _validate_id(simulation_case_id, "simulation_case_id")
        if workflow_step_id:
            _validate_id(workflow_step_id, "workflow_step_id")
        if report_id:
            _validate_id(report_id, "report_id")
        output_ids = [str(item) for item in _parse_json_list(output_artifact_ids_json, "output_artifact_ids_json")]
        figure_ids = [
            str(item)
            for item in _parse_json_list(
                figure_artifact_ids_json,
                "figure_artifact_ids_json",
            )
        ]
        finding_items = _parse_json_list(findings_json, "findings_json")
        for artifact_id in [*output_ids, *figure_ids]:
            _validate_id(artifact_id, "artifact_id")

        resolved_report_id = report_id or new_artifact_id()
        if get_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            resolved_report_id,
        ) is not None:
            raise ValueError(f"report_id 已存在，禁止覆盖旧报告: {resolved_report_id}")
        selected_artifacts = []
        if output_ids:
            for artifact_id in output_ids:
                artifact = get_artifact(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    artifact_id,
                )
                if artifact is not None:
                    selected_artifacts.append(artifact)
        else:
            selected_artifacts = list_artifacts(
                project_id,
                conversation_id,
                simulation_case_id,
            )

        figure_artifacts = []
        for artifact_id in figure_ids:
            figure_artifact = get_artifact_payload(
                project_id,
                conversation_id,
                simulation_case_id,
                artifact_id,
            )
            if not figure_artifact.get("content_urls"):
                raise ValueError(f"图表 Artifact 没有可展示内容: {artifact_id}")
            figure_artifacts.append(figure_artifact)

        report_dir = StateManager.ensure_dir(
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
            simulation_case_id,
            "artifacts",
            "reports",
            resolved_report_id,
        )
        if any(report_dir.iterdir()):
            raise ValueError(f"报告目录已存在内容，禁止覆盖: {report_dir}")
        report_path = report_dir / "simulation_report.md"
        lines = [
            f"# {title.strip() or 'Simulation Report'}",
            "",
            f"- project_id: `{project_id}`",
            f"- conversation_id: `{conversation_id}`",
            f"- simulation_case_id: `{simulation_case_id}`",
            f"- workflow_step_id: `{workflow_step_id or ''}`",
            "",
            "## Summary",
            "",
            summary_markdown.strip() or "No summary provided.",
            "",
            "## Figures",
            "",
        ]
        if figure_artifacts:
            for index, figure in enumerate(figure_artifacts, start=1):
                title = figure.get("name") or figure["artifact_id"]
                content_url = figure["content_urls"][0]["url"]
                lines.extend([
                    f"{index}. {title}",
                    f"   - artifact_id: `{figure['artifact_id']}`",
                    f"   - content: `{content_url}`",
                    f"![{title}]({content_url})",
                    "",
                ])
        else:
            lines.append("No figure Artifacts listed.")
        lines.extend([
            "",
            "## Key Findings",
            "",
        ])
        if finding_items:
            lines.extend(_markdown_lines_from_items(finding_items))
        else:
            lines.append("No findings listed.")
        lines.extend([
            "",
            "## Limitations",
            "",
            limitations_markdown.strip() or "No limitations provided.",
            "",
            "## Artifacts",
            "",
        ])
        if selected_artifacts:
            for artifact in selected_artifacts:
                lines.extend([
                    f"### {artifact.name or artifact.artifact_id}",
                    "",
                    f"- artifact_id: `{artifact.artifact_id}`",
                    f"- artifact_type: `{artifact.artifact_type}`",
                    f"- lifecycle_status: `{artifact.lifecycle_status}`",
                    f"- locations: `{json.dumps(artifact.locations, ensure_ascii=False)}`",
                    "",
                ])
        else:
            lines.append("No artifacts selected.")
        report_path.write_text("\n".join(lines), encoding="utf-8")

        artifact = register_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id=resolved_report_id,
            name="Simulation report",
            description="Auto-generated simulation report.",
            artifact_type="simulation_report",
            workflow_step_id=workflow_step_id or None,
            locations=[{"kind": "local_file", "path": str(report_path)}],
            source={"tool": "generate_simulation_report"},
            lifecycle_status="available",
            metadata={
                "input_artifact_ids": output_ids,
                "figure_artifact_ids": figure_ids,
                "finding_items": finding_items,
            },
        )
        artifact_payload = get_artifact_payload(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact.artifact_id,
        )
        return _json_response({
            "status": "ok",
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "artifact": artifact_payload,
        })
    except Exception as exc:
        return _json_response({"status": "error", "error": str(exc), "error_type": exc.__class__.__name__})


REPORT_CONTROL_TOOLS = [_handle_generate_simulation_report]
