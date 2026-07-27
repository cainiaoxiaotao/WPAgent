"""Deterministic lifecycle closure for simulation optimization runs."""

from __future__ import annotations

import json
import os
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from app.common.artifact import ArtifactManager
from app.common.workflow_step import WorkflowStepManager


def _filesystem_path(path: str | Path) -> Path:
    """Return a Windows long-path-safe Path for local inspection."""
    value = Path(path)
    if os.name != "nt":
        return value
    text = str(value.absolute())
    if text.startswith("\\\\?\\"):
        return Path(text)
    if text.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + text[2:])
    return Path("\\\\?\\" + text)


def _load_reports(workdir: str | Path) -> list[dict[str, Any]]:
    """Load root or per-Candidate optimization gate reports."""
    root = _filesystem_path(workdir)
    report_paths: list[Path] = []
    root_report = root / "bundle_validation.json"
    if root_report.is_file():
        report_paths.append(root_report)
    comparison_root = root / "comparisons"
    if comparison_root.is_dir():
        for candidate_dir in comparison_root.iterdir():
            report = candidate_dir / "bundle_validation.json"
            if candidate_dir.is_dir() and report.is_file():
                report_paths.append(report)

    reports: list[dict[str, Any]] = []
    for path in report_paths:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            reports.append({
                "valid": False,
                "completion_allowed": False,
                "errors": [f"Cannot read gate report {path.name}: {exc}"],
            })
            continue
        if isinstance(value, dict):
            reports.append(value)
        else:
            reports.append({
                "valid": False,
                "completion_allowed": False,
                "errors": [f"Gate report is not a JSON object: {path.name}"],
            })
    return reports


def _load_json_report(path: str | Path) -> dict[str, Any] | None:
    """Load one JSON gate report from a local file path."""
    try:
        value = json.loads(_filesystem_path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _load_report_from_bundle_zip(path: str | Path) -> dict[str, Any] | None:
    """Load bundle_validation.json from a published optimization ZIP."""
    try:
        with zipfile.ZipFile(_filesystem_path(path)) as archive:
            names = [
                name
                for name in archive.namelist()
                if name.endswith("bundle_validation.json")
            ]
            if not names:
                return None
            with archive.open(sorted(names)[-1]) as file:
                value = json.loads(file.read().decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, zipfile.BadZipFile):
        return None
    return value if isinstance(value, dict) else None


def _load_reports_from_workflow_artifacts(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
) -> list[dict[str, Any]]:
    """Load the latest published optimization gate report for one step."""
    step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
    )
    if step is None:
        return []

    for artifact_id in reversed(step.output_artifact_ids):
        artifact = ArtifactManager.get_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
        )
        if artifact is None:
            continue
        if artifact.artifact_type == "bundle_validation":
            for location in artifact.locations:
                if location.get("kind") != "local_file":
                    continue
                report = _load_json_report(str(location.get("path") or ""))
                if report is not None:
                    return [report]
        if artifact.artifact_type == "optimization_bundle":
            for location in artifact.locations:
                path = str(location.get("path") or "")
                if location.get("kind") != "local_file" or not path.endswith(".zip"):
                    continue
                report = _load_report_from_bundle_zip(path)
                if report is not None:
                    return [report]
    return []


def assess_optimization_closure(
    workdir: str | Path,
    artifact_publish_status: str | None,
    *,
    project_id: str = "",
    conversation_id: str = "",
    simulation_case_id: str = "",
    workflow_step_id: str = "",
) -> dict[str, Any]:
    """Decide business status from gates and Artifact publication."""
    reports = _load_reports(workdir)
    reports_loaded_from_artifacts = False
    if (
        not reports
        and project_id
        and conversation_id
        and simulation_case_id
        and workflow_step_id
    ):
        reports = _load_reports_from_workflow_artifacts(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
        )
        reports_loaded_from_artifacts = bool(reports)
    if not reports:
        return {
            "lifecycle_status": "blocked",
            "status_reason": "优化包门禁报告尚未生成。",
            "gate_count": 0,
        }

    invalid_reports = [report for report in reports if not report.get("valid")]
    if invalid_reports:
        first_errors = invalid_reports[0].get("errors")
        detail = (
            str(first_errors[0])
            if isinstance(first_errors, list) and first_errors
            else "门禁报告标记为无效。"
        )
        return {
            "lifecycle_status": "blocked",
            "status_reason": f"优化包门禁未通过：{detail}",
            "gate_count": len(reports),
        }

    if (
        artifact_publish_status not in {"succeeded", "previously_published"}
        and not reports_loaded_from_artifacts
    ):
        reason = (
            "优化包 Artifact 发布失败。"
            if artifact_publish_status == "failed"
            else "优化包尚未发布为 Artifact。"
        )
        return {
            "lifecycle_status": "blocked",
            "status_reason": reason,
            "gate_count": len(reports),
        }

    if not all(report.get("completion_allowed") for report in reports):
        return {
            "lifecycle_status": "blocked",
            "status_reason": "优化比较与发布已完成，等待用户作出最终决定。",
            "gate_count": len(reports),
        }

    return {
        "lifecycle_status": "completed",
        "status_reason": "优化包门禁全部通过，终局决策已确认且 Artifact 已发布。",
        "gate_count": len(reports),
    }


def optimization_publication_error(
    workdir: str | Path,
    *,
    project_id: str = "",
    conversation_id: str = "",
    simulation_case_id: str = "",
    workflow_step_id: str = "",
) -> str | None:
    """Return why an optimization bundle cannot yet be published."""
    reports = _load_reports(workdir)
    if (
        not reports
        and project_id
        and conversation_id
        and simulation_case_id
        and workflow_step_id
    ):
        reports = _load_reports_from_workflow_artifacts(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
        )
    if not reports:
        return "Optimization bundle cannot be published before gate reports exist."
    invalid_reports = [report for report in reports if not report.get("valid")]
    if invalid_reports:
        first_errors = invalid_reports[0].get("errors")
        detail = (
            str(first_errors[0])
            if isinstance(first_errors, list) and first_errors
            else "gate report is invalid"
        )
        return f"Optimization bundle gate has not passed: {detail}"
    return None


def finalize_optimization_workflow(
    *,
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    workdir: str | Path,
    artifact_publish_status: str | None,
) -> dict[str, Any]:
    """Apply deterministic optimization closure to the active WorkflowStep."""
    step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
    )
    if step is None:
        assessment = assess_optimization_closure(
            workdir,
            artifact_publish_status,
        )
        return {**assessment, "updated": False, "error": "WorkflowStep not found"}
    assessment = assess_optimization_closure(
        workdir,
        artifact_publish_status,
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
    )

    metadata = step.metadata or {}
    if (
        assessment.get("gate_count") == 0
        and step.lifecycle_status == "blocked"
        and metadata.get("optimization_bundle_artifact_id")
        and metadata.get("decision_status") == "waiting_user_decision"
    ):
        return {
            "lifecycle_status": step.lifecycle_status,
            "status_reason": step.status_reason,
            "gate_count": 0,
            "updated": False,
            "preserved_existing_decision_wait": True,
        }

    target = assessment["lifecycle_status"]
    if step.lifecycle_status == "completed":
        return {
            **assessment,
            "updated": False,
            "error": (
                "WorkflowStep was completed before deterministic "
                "optimization closure"
                if target != "completed"
                else None
            ),
        }
    if step.lifecycle_status not in {"running", "blocked"}:
        return {
            **assessment,
            "updated": False,
            "error": f"WorkflowStep cannot close from {step.lifecycle_status}",
        }

    updates: dict[str, Any] = {
        "lifecycle_status": target,
        "status_reason": assessment["status_reason"],
    }
    if step.lifecycle_status == "blocked" and target == "completed":
        WorkflowStepManager.update_workflow_step(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
            {
                "lifecycle_status": "running",
                "status_reason": "终局优化门禁通过，正在完成步骤。",
            },
        )
    if target == "completed":
        updates["completed_at"] = datetime.now().isoformat()
    WorkflowStepManager.update_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        updates,
    )
    return {**assessment, "updated": True}
