"""Experience extraction and controlled evolution engine."""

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


class ExperienceEvolutionEngine:
    """Extract evidence-backed experience candidates without publishing them."""

    @classmethod
    def extract_candidates(
        cls,
        project_id: str,
        case_id: str,
        extraction_id: str | None = None,
    ) -> dict[str, Any]:
        case = CaseManager.get_case(project_id, case_id)
        if case is None:
            return {"status": "not_found", "case": None}
        artifacts = ArtifactManager.list_artifacts(project_id, case_id)
        issue_records = cls._read_issue_records(project_id)
        candidates = cls._build_candidates(case_id, artifacts, issue_records)
        extraction_id = extraction_id or f"experience_extraction_{case_id}_{_stamp()}"
        out_dir = StateManager.ensure_dir(project_id, "cases", case_id, "reports", "experience")
        report_path = out_dir / f"{extraction_id}.json"
        report = {
            "artifact_id": extraction_id,
            "artifact_type": "experience_extraction",
            "project_id": project_id,
            "case_id": case_id,
            "stage": "experience_and_evolution",
            "status": "candidates_created" if candidates else "no_candidates",
            "candidate_count": len(candidates),
            "candidates": candidates,
            "source_artifact_ids": [artifact.artifact_id for artifact in artifacts],
            "issue_record_count": len(issue_records),
            "created_at": _now(),
            "auto_published": False,
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        artifact = Artifact(
            artifact_id=extraction_id,
            artifact_type="experience_extraction",
            case_id=case_id,
            project_id=project_id,
            path=str(report_path),
            status=report["status"],
            contract_version="experience_extraction_v1",
            provenance={"source_artifact_ids": report["source_artifact_ids"]},
            metadata={"candidate_count": len(candidates), "auto_published": False},
        )
        ArtifactManager.register_artifact(project_id, case_id, artifact)
        EventBus.emit(
            "experience.candidates.extracted",
            {"extraction_id": extraction_id, "candidate_count": len(candidates)},
            project_id=project_id,
            case_id=case_id,
        )
        return {
            "status": report["status"],
            "stage": "experience_and_evolution",
            "case_id": case_id,
            "extraction_artifact": artifact.to_dict(),
            "candidates": candidates,
            "auto_published": False,
        }

    @staticmethod
    def _read_issue_records(project_id: str) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for scope in ["wrf", "palm"]:
            records.extend(StateManager.read_jsonl(project_id, "diagnosis", scope, "issue_resolution_registry.jsonl"))
        return records

    @staticmethod
    def _build_candidates(
        case_id: str,
        artifacts: list[Artifact],
        issue_records: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        passed_validations = [
            artifact for artifact in artifacts
            if artifact.artifact_type in {"wrf_output_validation", "palm_output_validation"}
            and artifact.status == "passed"
        ]
        reports = [artifact for artifact in artifacts if artifact.artifact_type == "visualization_report"]
        if passed_validations and reports:
            candidates.append({
                "candidate_id": f"candidate_success_{case_id}_{len(candidates) + 1:03d}",
                "candidate_type": "success_pattern",
                "scope": "workflow",
                "evidence": [artifact.artifact_id for artifact in passed_validations + reports],
                "status": "pending_evaluation",
                "auto_publish": False,
            })
        for record in issue_records:
            if record.get("status") in {"candidate", "confirmed"}:
                candidates.append({
                    "candidate_id": f"candidate_issue_{record.get('issue_id', len(candidates))}",
                    "candidate_type": "issue_resolution_candidate",
                    "scope": record.get("scope", "unknown"),
                    "issue_id": record.get("issue_id"),
                    "applies_to_stages": record.get("applies_to_stages", []),
                    "evidence": record.get("evidence_artifacts", []),
                    "status": "pending_evaluation",
                    "auto_publish": False,
                })
        return candidates
