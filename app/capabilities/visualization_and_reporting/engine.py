"""Visualization and reporting engine."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from app.common.artifact import ArtifactManager
from app.common.case import CaseManager
from app.common.event_bus import EventBus
from app.common.models import Artifact
from app.common.state import StateManager


def _now() -> str:
    return datetime.now().isoformat()


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%dT%H%M%S")


class VisualizationReportingEngine:
    """Generate traceable report artifacts from validated outputs."""

    @classmethod
    def generate_report(
        cls,
        project_id: str,
        case_id: str,
        output_artifact_ids: list[str] | None = None,
        report_id: str | None = None,
    ) -> dict[str, Any]:
        case = CaseManager.get_case(project_id, case_id)
        if case is None:
            return {"status": "not_found", "case": None}
        outputs = cls._resolve_outputs(project_id, case_id, output_artifact_ids)
        validations = [
            artifact for artifact in ArtifactManager.list_artifacts(project_id, case_id)
            if artifact.artifact_type in {"wrf_output_validation", "palm_output_validation"}
        ]
        passed_validations = [artifact for artifact in validations if artifact.status == "passed"]
        if not outputs:
            return {
                "status": "blocked",
                "stage": "visualization_and_reporting",
                "error_type": "output_artifact_missing",
                "recommended_next_stage": "wrf-output-validation-or-palm-output-validation",
            }
        if not passed_validations:
            return {
                "status": "blocked",
                "stage": "visualization_and_reporting",
                "error_type": "validated_output_missing",
                "recommended_next_stage": "wrf-output-validation-or-palm-output-validation",
            }

        report_id = report_id or f"simulation_report_{case_id}_{_stamp()}"
        report_dir = StateManager.ensure_dir(project_id, "cases", case_id, "reports", report_id)
        report_path = report_dir / "report.md"
        manifest_path = report_dir / "manifest.json"
        analysis_scope = cls._analysis_scope(case.metadata)
        report_text = cls._render_report(case.to_dict(), outputs, passed_validations, analysis_scope)
        report_path.write_text(report_text, encoding="utf-8")
        manifest = {
            "artifact_id": report_id,
            "artifact_type": "visualization_report",
            "project_id": project_id,
            "case_id": case_id,
            "stage": "visualization_and_reporting",
            "status": "ready",
            "report_path": str(report_path),
            "output_artifact_ids": [artifact.artifact_id for artifact in outputs],
            "validation_artifact_ids": [artifact.artifact_id for artifact in passed_validations],
            "analysis_scope": analysis_scope,
            "created_at": _now(),
        }
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        artifact = Artifact(
            artifact_id=report_id,
            artifact_type="visualization_report",
            case_id=case_id,
            project_id=project_id,
            path=str(manifest_path),
            status="ready",
            contract_version="visualization_report_v1",
            provenance={
                "output_artifact_ids": manifest["output_artifact_ids"],
                "validation_artifact_ids": manifest["validation_artifact_ids"],
            },
            metadata={"report_path": str(report_path), "analysis_scope": analysis_scope},
        )
        ArtifactManager.register_artifact(project_id, case_id, artifact)
        EventBus.emit(
            "visualization.report.generated",
            {"report_id": report_id},
            project_id=project_id,
            case_id=case_id,
        )
        return {
            "status": "ready",
            "stage": "visualization_and_reporting",
            "case_id": case_id,
            "artifacts": [artifact.to_dict()],
            "report_path": str(report_path),
            "analysis_scope": analysis_scope,
            "next_stage": "experience-and-evolution",
        }

    @staticmethod
    def _resolve_outputs(project_id: str, case_id: str, artifact_ids: list[str] | None) -> list[Artifact]:
        if artifact_ids:
            return [
                artifact for artifact_id in artifact_ids
                if (artifact := ArtifactManager.get_artifact(project_id, case_id, artifact_id)) is not None
            ]
        outputs: list[Artifact] = []
        for artifact_type in ["wrfout", "palm_output"]:
            outputs.extend(ArtifactManager.list_artifacts(project_id, case_id, artifact_type))
        return outputs

    @staticmethod
    def _analysis_scope(metadata: dict[str, Any]) -> dict[str, Any]:
        return {
            "area_basis": "target_area",
            "time_basis": "target_time",
            "target_area": metadata.get("target_area") or metadata.get("location", {}),
            "target_time": metadata.get("target_time") or metadata.get("time_range", {}),
            "simulation_scope_used_for_context": True,
        }

    @staticmethod
    def _render_report(
        case: dict[str, Any],
        outputs: list[Artifact],
        validations: list[Artifact],
        analysis_scope: dict[str, Any],
    ) -> str:
        lines = [
            "# Simulation Report",
            "",
            f"- project_id: `{case['project_id']}`",
            f"- case_id: `{case['case_id']}`",
            f"- generated_at: `{_now()}`",
            "",
            "## Analysis Scope",
            "",
            "- Main conclusions are based on `target_area` and `target_time`.",
            "- Expanded simulation domain/time, if any, is treated as context rather than the user target.",
            "",
            "```json",
            json.dumps(analysis_scope, ensure_ascii=False, indent=2),
            "```",
            "",
            "## Output Artifacts",
            "",
        ]
        for artifact in outputs:
            lines.append(f"- `{artifact.artifact_id}`，type=`{artifact.artifact_type}`，status=`{artifact.status}`")
        lines.extend(["", "## Validation Artifacts", ""])
        for artifact in validations:
            lines.append(f"- `{artifact.artifact_id}`，type=`{artifact.artifact_type}`，status=`{artifact.status}`")
        lines.extend([
            "",
            "## Summary",
            "",
            "Outputs have passed the available validation gates and are ready for user-facing review.",
            "",
        ])
        return "\n".join(lines)
