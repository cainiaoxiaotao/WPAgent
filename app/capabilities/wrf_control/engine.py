"""Deterministic WRF capability engine.

This module implements the first WRF-side capability slice:
namelist generation, namelist validation, and run submission preparation.
It intentionally keeps LLM-facing tools thin and keeps rules/artifacts here.
"""

from __future__ import annotations

import json
import re
import shutil
import uuid
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from app.capabilities.remote_access.policy import build_remote_case_root
from app.common.artifact import ArtifactManager
from app.common.case import CaseManager
from app.common.event_bus import EventBus
from app.common.job import JobManager
from app.common.models import Artifact, Job, RemoteJobRef
from app.common.state import StateManager


_V4_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_PLACEHOLDER_RE = re.compile(r"(\{\{.*?\}\}|<[^>\n]+>)")


def _now() -> str:
    return datetime.now().isoformat()


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%dT%H%M%S")


def _deep_merge(base: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _as_list(value: Any, max_dom: int, default: Any) -> list[Any]:
    if value is None:
        return [default for _ in range(max_dom)]
    if isinstance(value, list):
        if len(value) >= max_dom:
            return value[:max_dom]
        return value + [value[-1] if value else default for _ in range(max_dom - len(value))]
    return [value for _ in range(max_dom)]


def _quote(values: list[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _csv(values: list[Any]) -> str:
    return ", ".join(str(v).lower() if isinstance(v, bool) else str(v) for v in values)


def _load_remote_config() -> dict[str, str]:
    cfg_path = _V4_ROOT / "config" / "user_config.yaml"
    if not cfg_path.exists():
        return {"ssh_alias": "wrf-server", "workspace_root": "/tmp/wpagent"}
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    server_cfg = raw.get("server", {})
    wrf_cfg = raw.get("wrf", {})
    remote_cfg = raw.get("remote", {})
    return {
        "ssh_alias": str(server_cfg.get("ssh_alias", "wrf-server")),
        "workspace_root": str(
            remote_cfg.get("workspace_root")
            or wrf_cfg.get("home")
            or "/tmp/wpagent"
        ).rstrip("/"),
    }


@dataclass
class _ValidationIssue:
    code: str
    message: str
    severity: str
    field: str | None = None
    suggested_fix: Any = None

    def to_dict(self) -> dict[str, Any]:
        data = {
            "code": self.code,
            "message": self.message,
            "severity": self.severity,
        }
        if self.field:
            data["field"] = self.field
        if self.suggested_fix is not None:
            data["suggested_fix"] = self.suggested_fix
        return data


class WrfControlEngine:
    """WRF stage implementation behind LLM-visible control tools."""

    @classmethod
    def generate_namelist(
        cls,
        project_id: str,
        case_id: str,
        config: dict[str, Any] | None = None,
        artifact_id: str | None = None,
        version: str = "v1",
    ) -> dict[str, Any]:
        case = CaseManager.get_case(project_id, case_id)
        if case is None:
            return {"status": "not_found", "case": None}

        merged = cls._build_config(case.metadata, config or {})
        issues = cls._validate_config(merged, check_files=False)
        errors = [issue.to_dict() for issue in issues if issue.severity == "error"]
        warnings = [issue.to_dict() for issue in issues if issue.severity == "warning"]
        if errors:
            return {
                "status": "wrf_namelist_generation_error",
                "stage": "wrf_namelist_generation",
                "error_type": "no_valid_candidate_config",
                "errors": errors,
                "warnings": warnings,
                "recommended_next_stage": "wrf-namelist-generation",
            }

        artifact_id = artifact_id or f"wrf_namelist_{case_id}_{version}"
        config_dir = StateManager.ensure_dir(
            project_id, "cases", case_id, "wrf", "config", version
        )
        namelist_wps = cls._render_namelist_wps(merged)
        namelist_input = cls._render_namelist_input(merged)
        (config_dir / "namelist.wps").write_text(namelist_wps, encoding="utf-8")
        (config_dir / "namelist.input").write_text(namelist_input, encoding="utf-8")

        provenance = cls._build_provenance(merged, case.metadata, config or {}, warnings)
        (config_dir / "parameter_provenance.json").write_text(
            json.dumps(provenance, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        manifest = {
            "artifact_id": artifact_id,
            "artifact_type": "wrf_namelist_config",
            "project_id": project_id,
            "case_id": case_id,
            "stage": "wrf_namelist_generation",
            "config_dir": str(config_dir),
            "files": ["namelist.wps", "namelist.input", "parameter_provenance.json"],
            "config": merged,
            "warnings": warnings,
            "created_at": _now(),
            "contract_version": "wrf_namelist_config_v1",
        }
        manifest_path = config_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        artifact = Artifact(
            artifact_id=artifact_id,
            artifact_type="wrf_namelist_config",
            case_id=case_id,
            project_id=project_id,
            path=str(manifest_path),
            status="available",
            contract_version="wrf_namelist_config_v1",
            provenance=provenance,
            metadata={"config_dir": str(config_dir), "version": version},
        )
        ArtifactManager.register_artifact(project_id, case_id, artifact)
        EventBus.emit(
            "wrf.namelist.generated",
            {"artifact_id": artifact_id, "warnings": warnings},
            project_id=project_id,
            case_id=case_id,
        )
        return {
            "status": "ready",
            "stage": "wrf_namelist_generation",
            "case_id": case_id,
            "artifact": artifact.to_dict(),
            "config_dir": str(config_dir),
            "files": manifest["files"],
            "warnings": warnings,
            "key_decisions": provenance["key_decisions"],
            "next_stage": "wrf-namelist-validation",
        }

    @classmethod
    def validate_namelist(
        cls,
        project_id: str,
        case_id: str,
        namelist_artifact_id: str | None = None,
        validation_artifact_id: str | None = None,
    ) -> dict[str, Any]:
        artifact = cls._resolve_artifact(
            project_id, case_id, namelist_artifact_id, "wrf_namelist_config"
        )
        if artifact is None:
            return {
                "status": "failed",
                "stage": "wrf_namelist_validation",
                "error_type": "artifact_missing",
                "errors": [{
                    "code": "NAMELIST_ARTIFACT_MISSING",
                    "message": "未找到 WRF namelist artifact。",
                    "severity": "error",
                }],
                "allowed_next_stage": None,
                "recommended_next_stage": "wrf-namelist-generation",
            }

        manifest_path = Path(artifact.path)
        manifest = cls._load_manifest(manifest_path)
        config_dir = Path(manifest.get("config_dir", manifest_path.parent))
        config = manifest.get("config", {})
        issues = cls._validate_files(config_dir) + cls._validate_config(config, check_files=True)
        errors = [issue.to_dict() for issue in issues if issue.severity == "error"]
        warnings = [issue.to_dict() for issue in issues if issue.severity == "warning"]
        status = "passed" if not errors else "failed"

        validation_artifact_id = (
            validation_artifact_id
            or f"wrf_namelist_validation_{case_id}_{_stamp()}"
        )
        validation_dir = StateManager.ensure_dir(
            project_id, "cases", case_id, "wrf", "validation"
        )
        report_path = validation_dir / f"{validation_artifact_id}.json"
        report = {
            "artifact_id": validation_artifact_id,
            "artifact_type": "wrf_namelist_validation",
            "project_id": project_id,
            "case_id": case_id,
            "stage": "wrf_namelist_validation",
            "status": status,
            "source_artifact_id": artifact.artifact_id,
            "errors": errors,
            "warnings": warnings,
            "allowed_next_stage": "wrf-execution" if status == "passed" else None,
            "recommended_next_stage": (
                "wrf-execution" if status == "passed" else "wrf-namelist-generation"
            ),
            "created_at": _now(),
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        validation_artifact = Artifact(
            artifact_id=validation_artifact_id,
            artifact_type="wrf_namelist_validation",
            case_id=case_id,
            project_id=project_id,
            path=str(report_path),
            status=status,
            contract_version="wrf_namelist_validation_v1",
            provenance={"source_artifact_id": artifact.artifact_id},
            metadata={"allowed_next_stage": report["allowed_next_stage"]},
        )
        ArtifactManager.register_artifact(project_id, case_id, validation_artifact)
        EventBus.emit(
            "wrf.namelist.validated",
            {"artifact_id": validation_artifact_id, "status": status},
            project_id=project_id,
            case_id=case_id,
        )
        return {
            "status": status,
            "stage": "wrf_namelist_validation",
            "case_id": case_id,
            "validation_artifact": validation_artifact.to_dict(),
            "errors": errors,
            "warnings": warnings,
            "allowed_next_stage": report["allowed_next_stage"],
            "recommended_next_stage": report["recommended_next_stage"],
        }

    @classmethod
    def run_wrf(
        cls,
        project_id: str,
        case_id: str,
        namelist_artifact_id: str | None = None,
        validation_artifact_id: str | None = None,
        run_id: str | None = None,
        submit: bool = False,
        scheduler: str = "manual",
    ) -> dict[str, Any]:
        namelist_artifact = cls._resolve_artifact(
            project_id, case_id, namelist_artifact_id, "wrf_namelist_config"
        )
        validation_artifact = cls._resolve_artifact(
            project_id, case_id, validation_artifact_id, "wrf_namelist_validation"
        )
        validation_status = cls._validation_status(validation_artifact)
        if validation_status != "passed":
            return {
                "status": "blocked",
                "stage": "wrf_execution",
                "error_type": "validation_not_passed",
                "message": "WRF 运行前必须先通过 wrf-namelist-validation。",
                "validation_artifact_id": validation_artifact.artifact_id if validation_artifact else None,
                "recommended_next_stage": "wrf-namelist-validation",
            }
        if namelist_artifact is None:
            return {
                "status": "blocked",
                "stage": "wrf_execution",
                "error_type": "namelist_artifact_missing",
                "recommended_next_stage": "wrf-namelist-generation",
            }

        run_id = run_id or f"wrf_run_{_stamp()}_{uuid.uuid4().hex[:6]}"
        run_dir = StateManager.ensure_dir(
            project_id, "cases", case_id, "wrf", "runs", run_id
        )
        remote_cfg = _load_remote_config()
        remote_case_root = build_remote_case_root(remote_cfg["workspace_root"], project_id, case_id)
        remote_run_dir = str(PurePosixPath(remote_case_root) / "wrf" / "runs" / run_id)
        job_id = f"job_wrf_{run_id}"
        remote_ref = RemoteJobRef(
            remote_id=f"pending_{run_id}",
            ssh_alias=remote_cfg["ssh_alias"],
            remote_dir=remote_run_dir,
            status="pending",
        )
        job_status = "pending"
        manifest = {
            "run_id": run_id,
            "project_id": project_id,
            "case_id": case_id,
            "stage": "wrf_execution",
            "submit_requested": submit,
            "submit_mode": "prepared_only",
            "scheduler": scheduler,
            "local_run_dir": str(run_dir),
            "remote_run_dir": remote_run_dir,
            "job_id": job_id,
            "namelist_artifact_id": namelist_artifact.artifact_id,
            "validation_artifact_id": validation_artifact.artifact_id,
            "created_at": _now(),
            "recovery_state": {
                "can_resume": True,
                "next_stage": "wrf-job-monitoring",
                "requires_remote_submission": True,
            },
        }
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        artifact = Artifact(
            artifact_id=f"wrf_run_manifest_{run_id}",
            artifact_type="wrf_run_manifest",
            case_id=case_id,
            project_id=project_id,
            path=str(manifest_path),
            status="available",
            contract_version="wrf_run_manifest_v1",
            provenance={
                "namelist_artifact_id": namelist_artifact.artifact_id,
                "validation_artifact_id": validation_artifact.artifact_id,
            },
            metadata={"run_id": run_id, "remote_run_dir": remote_run_dir},
        )
        ArtifactManager.register_artifact(project_id, case_id, artifact)
        job = Job(
            job_id=job_id,
            case_id=case_id,
            project_id=project_id,
            job_type="wrf",
            status=job_status,
            remote_ref=remote_ref,
            metadata={
                "run_id": run_id,
                "scheduler": scheduler,
                "run_manifest_artifact_id": artifact.artifact_id,
                "submit_mode": manifest["submit_mode"],
            },
        )
        JobManager.create_job(project_id, case_id, job)
        EventBus.emit(
            "wrf.run.prepared",
            {"run_id": run_id, "job_id": job_id, "submit": submit},
            project_id=project_id,
            case_id=case_id,
        )
        return {
            "status": "prepared",
            "stage": "wrf_execution",
            "case_id": case_id,
            "run_id": run_id,
            "job": job.to_dict(),
            "run_manifest": artifact.to_dict(),
            "remote_run_dir": remote_run_dir,
            "next_stage": "wrf-job-monitoring",
            "note": "已登记 WRF 运行状态；当前实现不会实际提交远程作业。",
        }

    @classmethod
    def check_job(
        cls,
        project_id: str,
        case_id: str,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        job = cls._resolve_job(project_id, case_id, job_id)
        if job is None:
            return {
                "status": "unknown",
                "stage": "wrf_job_monitoring",
                "error_type": "job_context_missing",
                "recommended_next_stage": "wrf-execution",
            }

        manifest_artifact = cls._resolve_artifact(
            project_id,
            case_id,
            job.metadata.get("run_manifest_artifact_id"),
            "wrf_run_manifest",
        )
        manifest = cls._load_manifest(Path(manifest_artifact.path)) if manifest_artifact else {}
        local_run_dir = Path(manifest.get("local_run_dir", ""))
        detected_outputs = cls._detect_local_wrfout(local_run_dir)
        log_excerpt = cls._read_log_excerpt(local_run_dir)
        status = cls._derive_job_status(job.status, detected_outputs, log_excerpt)
        if status != job.status:
            JobManager.update_job_status(project_id, case_id, job.job_id, status)
            job = JobManager.get_job(project_id, case_id, job.job_id) or job

        next_stage = None
        recommended_next_stage = None
        if status == "completed":
            next_stage = "wrf-output-collection"
        elif status == "failed":
            recommended_next_stage = "wrf-diagnosis-and-repair"

        monitor_dir = StateManager.ensure_dir(project_id, "cases", case_id, "wrf", "monitoring")
        report_id = f"wrf_job_monitoring_{job.job_id}_{_stamp()}"
        report_path = monitor_dir / f"{report_id}.json"
        report = {
            "artifact_id": report_id,
            "artifact_type": "wrf_job_monitoring",
            "project_id": project_id,
            "case_id": case_id,
            "stage": "wrf_job_monitoring",
            "status": status,
            "job_id": job.job_id,
            "run_id": job.metadata.get("run_id"),
            "remote_job_id": job.remote_ref.remote_id if job.remote_ref else None,
            "remote_run_dir": job.remote_ref.remote_dir if job.remote_ref else None,
            "local_run_dir": str(local_run_dir) if local_run_dir else "",
            "detected_outputs": detected_outputs,
            "log_excerpt": log_excerpt,
            "next_stage": next_stage,
            "recommended_next_stage": recommended_next_stage,
            "created_at": _now(),
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        artifact = Artifact(
            artifact_id=report_id,
            artifact_type="wrf_job_monitoring",
            case_id=case_id,
            project_id=project_id,
            path=str(report_path),
            status=status,
            contract_version="wrf_job_monitoring_v1",
            provenance={"job_id": job.job_id, "run_manifest_artifact_id": manifest_artifact.artifact_id if manifest_artifact else None},
            metadata={"run_id": job.metadata.get("run_id")},
        )
        ArtifactManager.register_artifact(project_id, case_id, artifact)
        EventBus.emit(
            "wrf.job.monitored",
            {"job_id": job.job_id, "status": status},
            project_id=project_id,
            case_id=case_id,
        )
        return {
            "status": status,
            "stage": "wrf_job_monitoring",
            "case_id": case_id,
            "job": job.to_dict(),
            "monitoring_artifact": artifact.to_dict(),
            "detected_outputs": detected_outputs,
            "log_excerpt": log_excerpt,
            "next_stage": next_stage,
            "recommended_next_stage": recommended_next_stage,
        }

    @classmethod
    def collect_outputs(
        cls,
        project_id: str,
        case_id: str,
        job_id: str | None = None,
        session_id: str | None = None,
        cleanup_remote_large_files: bool = True,
    ) -> dict[str, Any]:
        job = cls._resolve_job(project_id, case_id, job_id)
        if job is None:
            return {
                "status": "wrf_output_collection_error",
                "stage": "wrf_output_collection",
                "error_type": "job_context_missing",
                "recommended_next_stage": "wrf-job-monitoring",
            }
        if job.status != "completed":
            return {
                "status": "wrf_output_collection_error",
                "stage": "wrf_output_collection",
                "error_type": "job_not_completed",
                "job_status": job.status,
                "recommended_next_stage": "wrf-job-monitoring",
            }

        manifest_artifact = cls._resolve_artifact(
            project_id,
            case_id,
            job.metadata.get("run_manifest_artifact_id"),
            "wrf_run_manifest",
        )
        if manifest_artifact is None:
            return {
                "status": "wrf_output_collection_error",
                "stage": "wrf_output_collection",
                "error_type": "run_manifest_missing",
                "recommended_next_stage": "wrf-diagnosis-and-repair",
            }
        run_manifest = cls._load_manifest(Path(manifest_artifact.path))
        run_id = str(run_manifest["run_id"])
        run_dir = StateManager.ensure_dir(project_id, "cases", case_id, "wrf", "runs", run_id)
        outputs_dir = run_dir / "outputs"
        logs_dir = run_dir / "logs"
        outputs_dir.mkdir(parents=True, exist_ok=True)
        logs_dir.mkdir(parents=True, exist_ok=True)

        source_files = cls._detect_local_wrfout(run_dir)
        if not source_files:
            return {
                "status": "wrf_output_collection_error",
                "stage": "wrf_output_collection",
                "error_type": "remote_output_missing",
                "message": "当前 run 目录中未找到 wrfout 文件；真实远程下载应先通过 remote_control 完成。",
                "recommended_next_stage": "wrf-diagnosis-and-repair",
            }

        downloaded_files: list[dict[str, Any]] = []
        artifacts: list[dict[str, Any]] = []
        for item in source_files:
            src = Path(item["local_path"])
            domain = item["domain"]
            target_dir = outputs_dir / domain
            target_dir.mkdir(parents=True, exist_ok=True)
            dst = target_dir / src.name
            if src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
            file_record = {
                "type": "wrfout",
                "domain": domain,
                "remote_path": item.get("remote_path", ""),
                "local_path": str(dst.relative_to(run_dir)),
                "size_bytes": dst.stat().st_size,
                "checksum": None,
            }
            downloaded_files.append(file_record)
            artifact_id = f"wrfout_{run_id}_{domain}_{len(artifacts) + 1:03d}"
            artifact = Artifact(
                artifact_id=artifact_id,
                artifact_type="wrfout",
                case_id=case_id,
                project_id=project_id,
                path=str(dst),
                status="available",
                contract_version="wrfout_artifact_v1",
                provenance={
                    "run_id": run_id,
                    "job_id": job.job_id,
                    "run_manifest_artifact_id": manifest_artifact.artifact_id,
                },
                metadata={"domain": domain, "session_id": session_id or ""},
            )
            ArtifactManager.register_artifact(project_id, case_id, artifact)
            artifacts.append(artifact.to_dict())

        for log_name in ["rsl.error.0000", "rsl.out.0000", "submission.log"]:
            src = run_dir / log_name
            if src.is_file():
                shutil.copy2(src, logs_dir / log_name)

        collection_report = {
            "project_id": project_id,
            "case_id": case_id,
            "session_id": session_id or "",
            "wrf_run_id": run_id,
            "job_id": job.job_id,
            "remote_job_id": job.remote_ref.remote_id if job.remote_ref else None,
            "remote_run_dir": job.remote_ref.remote_dir if job.remote_ref else run_manifest.get("remote_run_dir", ""),
            "local_run_dir": str(run_dir),
            "downloaded_files": downloaded_files,
            "remote_cleanup": {
                "status": "pending",
                "policy": "delete_large_outputs_after_verified_download",
                "requested": cleanup_remote_large_files,
                "deleted_files": [],
                "note": "真实删除必须通过 remote_control.delete_remote_files 执行并记录结果。",
            },
            "created_at": _now(),
        }
        report_dir = run_dir / "diagnostics"
        report_dir.mkdir(parents=True, exist_ok=True)
        report_path = report_dir / "collection_report.json"
        report_path.write_text(json.dumps(collection_report, ensure_ascii=False, indent=2), encoding="utf-8")
        readme_path = run_dir / "README.md"
        readme_path.write_text(cls._build_collection_readme(collection_report), encoding="utf-8")

        collection_artifact = Artifact(
            artifact_id=f"wrf_output_collection_{run_id}",
            artifact_type="wrf_output_collection",
            case_id=case_id,
            project_id=project_id,
            path=str(report_path),
            status="ready",
            contract_version="wrf_output_collection_v1",
            provenance={"run_id": run_id, "job_id": job.job_id},
            metadata={
                "run_id": run_id,
                "session_id": session_id or "",
                "readme_path": str(readme_path),
            },
        )
        ArtifactManager.register_artifact(project_id, case_id, collection_artifact)
        EventBus.emit(
            "wrf.outputs.collected",
            {"run_id": run_id, "artifact_count": len(artifacts)},
            project_id=project_id,
            case_id=case_id,
        )
        return {
            "status": "ready",
            "stage": "wrf_output_collection",
            "case_id": case_id,
            "run_id": run_id,
            "artifacts": artifacts,
            "collection_artifact": collection_artifact.to_dict(),
            "collection_report": str(report_path),
            "readme": str(readme_path),
            "remote_cleanup": collection_report["remote_cleanup"],
            "next_stage": "wrf-output-validation",
        }

    @classmethod
    def validate_output(
        cls,
        project_id: str,
        case_id: str,
        wrfout_artifact_ids: list[str] | None = None,
        reference_artifact_ids: list[str] | None = None,
        require_l3: bool = True,
        validation_artifact_id: str | None = None,
    ) -> dict[str, Any]:
        wrfout_artifacts = cls._resolve_many_artifacts(
            project_id, case_id, wrfout_artifact_ids, "wrfout"
        )
        if not wrfout_artifacts:
            return {
                "status": "failed",
                "stage": "wrf_output_validation",
                "failed_level": "L1",
                "errors": [{
                    "code": "WRFOUT_ARTIFACT_MISSING",
                    "message": "未找到可验证的 wrfout artifact。",
                    "severity": "error",
                }],
                "recommended_next_stage": "wrf-diagnosis-and-repair",
            }

        l1 = cls._validate_output_l1(wrfout_artifacts)
        if l1["status"] != "passed":
            return cls._write_output_validation_report(
                project_id, case_id, validation_artifact_id, "failed", "L1", l1, None, None
            )

        l2 = cls._validate_output_l2(wrfout_artifacts)
        if l2["status"] == "failed":
            return cls._write_output_validation_report(
                project_id, case_id, validation_artifact_id, "failed", "L2", l1, l2, None
            )

        references = cls._resolve_reference_artifacts(project_id, case_id, reference_artifact_ids)
        if require_l3 and not references:
            l3 = {
                "status": "needs_reference_data",
                "missing_reference_data": [
                    {
                        "type": "era5_or_radar_reference",
                        "purpose": "L3 cross validation",
                        "message": "L3 交叉验证需要 ERA5、雷达或自定义参考数据 artifact。",
                    }
                ],
            }
            return cls._write_output_validation_report(
                project_id, case_id, validation_artifact_id, "needs_reference_data", "L3", l1, l2, l3
            )

        l3 = {
            "status": "passed",
            "check_type": "artifact_presence",
            "reference_artifacts": [artifact.artifact_id for artifact in references],
            "checks": ["reference_artifacts_available"],
        }
        return cls._write_output_validation_report(
            project_id, case_id, validation_artifact_id, "passed", None, l1, l2, l3
        )

    @classmethod
    def diagnose_failure(
        cls,
        project_id: str,
        case_id: str,
        failure_source: str | None = None,
        error_summary: dict[str, Any] | None = None,
        diagnosis_artifact_id: str | None = None,
    ) -> dict[str, Any]:
        evidence = cls._collect_failure_evidence(project_id, case_id, failure_source, error_summary or {})
        diagnosis = cls._build_diagnosis(evidence)
        diagnosis_artifact_id = diagnosis_artifact_id or f"wrf_diagnosis_{case_id}_{_stamp()}"
        diagnosis_dir = StateManager.ensure_dir(project_id, "cases", case_id, "diagnosis", "wrf")
        report_path = diagnosis_dir / f"{diagnosis_artifact_id}.json"
        report = {
            "artifact_id": diagnosis_artifact_id,
            "artifact_type": "wrf_diagnosis",
            "project_id": project_id,
            "case_id": case_id,
            "stage": "wrf_diagnosis_and_repair",
            "status": "diagnosed",
            "failure_source": evidence["failure_source"],
            "evidence": evidence,
            "diagnosis": diagnosis["diagnosis"],
            "recommended_fixes": diagnosis["recommended_fixes"],
            "next_stage": "wrf-retry-management",
            "created_at": _now(),
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        artifact = Artifact(
            artifact_id=diagnosis_artifact_id,
            artifact_type="wrf_diagnosis",
            case_id=case_id,
            project_id=project_id,
            path=str(report_path),
            status="diagnosed",
            contract_version="wrf_diagnosis_v1",
            provenance={"failure_source": evidence["failure_source"]},
            metadata={"recommended_next_stage": "wrf-retry-management"},
        )
        ArtifactManager.register_artifact(project_id, case_id, artifact)
        cls._append_issue_resolution_candidate(project_id, report)
        EventBus.emit(
            "wrf.failure.diagnosed",
            {"artifact_id": diagnosis_artifact_id, "failure_type": diagnosis["diagnosis"]["failure_type"]},
            project_id=project_id,
            case_id=case_id,
        )
        return {
            "status": "diagnosed",
            "stage": "wrf_diagnosis_and_repair",
            "case_id": case_id,
            "diagnosis_artifact": artifact.to_dict(),
            "diagnosis": diagnosis["diagnosis"],
            "recommended_fixes": diagnosis["recommended_fixes"],
            "next_stage": "wrf-retry-management",
        }

    @classmethod
    def prepare_retry(
        cls,
        project_id: str,
        case_id: str,
        diagnosis_artifact_id: str | None = None,
        retry_id: str | None = None,
        user_confirmed: bool = False,
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        diagnosis_artifact = cls._resolve_artifact(
            project_id, case_id, diagnosis_artifact_id, "wrf_diagnosis"
        )
        if diagnosis_artifact is None:
            return {
                "status": "blocked",
                "stage": "wrf_retry_management",
                "error_type": "diagnosis_missing",
                "recommended_next_stage": "wrf-diagnosis-and-repair",
            }
        diagnosis_report = cls._load_manifest(Path(diagnosis_artifact.path))
        fixes = diagnosis_report.get("recommended_fixes", [])
        if not fixes:
            return {
                "status": "blocked",
                "stage": "wrf_retry_management",
                "error_type": "no_recommended_fix",
                "recommended_next_stage": "wrf-diagnosis-and-repair",
            }
        attempts = ArtifactManager.list_artifacts(project_id, case_id, "wrf_retry_plan")
        retry_from_stage = str(fixes[0].get("target_stage", "wrf-namelist-generation"))
        high_impact = any(fix.get("requires_confirmation") for fix in fixes)
        if len(attempts) >= max_attempts and not user_confirmed:
            return {
                "status": "needs_confirmation",
                "stage": "wrf_retry_management",
                "case_id": case_id,
                "questions": [f"该 case 已有 {len(attempts)} 次 WRF 重试记录，是否继续重试？"],
                "next_stage": None,
            }
        if high_impact and not user_confirmed:
            return {
                "status": "needs_confirmation",
                "stage": "wrf_retry_management",
                "case_id": case_id,
                "questions": ["诊断建议包含高影响修改，需要用户确认后才能进入重试。"],
                "next_stage": None,
            }

        retry_id = retry_id or f"wrf_retry_{len(attempts) + 1:03d}_{_stamp()}"
        retry_dir = StateManager.ensure_dir(project_id, "cases", case_id, "wrf", "retries")
        plan_path = retry_dir / f"{retry_id}.json"
        plan = {
            "artifact_id": retry_id,
            "artifact_type": "wrf_retry_plan",
            "project_id": project_id,
            "case_id": case_id,
            "stage": "wrf_retry_management",
            "status": "retry_planned",
            "retry_id": retry_id,
            "retry_from_stage": retry_from_stage,
            "diagnosis_artifact_id": diagnosis_artifact.artifact_id,
            "recommended_fixes": fixes,
            "required_user_confirmation": high_impact,
            "user_confirmed": user_confirmed,
            "next_stage": retry_from_stage,
            "boundary_policy": {
                "cannot_change_project_id": True,
                "cannot_change_case_id": True,
                "cannot_change_target_area_or_time": True,
                "palm_scope_excluded": True,
            },
            "created_at": _now(),
        }
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        artifact = Artifact(
            artifact_id=retry_id,
            artifact_type="wrf_retry_plan",
            case_id=case_id,
            project_id=project_id,
            path=str(plan_path),
            status="retry_planned",
            contract_version="wrf_retry_plan_v1",
            provenance={"diagnosis_artifact_id": diagnosis_artifact.artifact_id},
            metadata={"retry_from_stage": retry_from_stage},
        )
        ArtifactManager.register_artifact(project_id, case_id, artifact)
        EventBus.emit(
            "wrf.retry.planned",
            {"retry_id": retry_id, "retry_from_stage": retry_from_stage},
            project_id=project_id,
            case_id=case_id,
        )
        return {
            "status": "retry_planned",
            "stage": "wrf_retry_management",
            "case_id": case_id,
            "retry_id": retry_id,
            "retry_from_stage": retry_from_stage,
            "retry_plan_artifact": artifact.to_dict(),
            "required_user_confirmation": high_impact,
            "next_stage": retry_from_stage,
        }

    @classmethod
    def _resolve_job(cls, project_id: str, case_id: str, job_id: str | None) -> Job | None:
        if job_id:
            return JobManager.get_job(project_id, case_id, job_id)
        jobs = [job for job in JobManager.list_jobs(project_id, case_id) if job.job_type == "wrf"]
        return jobs[-1] if jobs else None

    @classmethod
    def _collect_failure_evidence(
        cls,
        project_id: str,
        case_id: str,
        failure_source: str | None,
        error_summary: dict[str, Any],
    ) -> dict[str, Any]:
        artifacts = ArtifactManager.list_artifacts(project_id, case_id)
        failed_artifacts = [
            artifact.to_dict()
            for artifact in artifacts
            if artifact.status in {"failed", "needs_reference_data", "blocked"}
        ]
        latest_validation = None
        for artifact in reversed(artifacts):
            if artifact.artifact_type in {"wrf_namelist_validation", "wrf_output_validation"}:
                latest_validation = artifact
                break
        latest_report = {}
        if latest_validation:
            try:
                latest_report = cls._load_manifest(Path(latest_validation.path))
            except Exception:
                latest_report = {}
        source = failure_source or latest_report.get("stage") or "unknown"
        summary = error_summary or {
            "message": "; ".join(
                str(item.get("message", item.get("code", "")))
                for item in latest_report.get("errors", [])[:3]
            ),
            "failed_level": latest_report.get("failed_level"),
        }
        return {
            "failure_source": source,
            "error_summary": summary,
            "latest_validation_artifact_id": latest_validation.artifact_id if latest_validation else None,
            "latest_validation_report": latest_report,
            "failed_artifacts": failed_artifacts,
        }

    @staticmethod
    def _build_diagnosis(evidence: dict[str, Any]) -> dict[str, Any]:
        text = json.dumps(evidence, ensure_ascii=False).lower()
        failure_source = str(evidence.get("failure_source", "unknown"))
        failed_level = evidence.get("error_summary", {}).get("failed_level")
        if "time_step_too_large" in text or "cfl" in text:
            failure_type = "cfl_or_timestep_risk"
            root_cause = "time_step 与网格分辨率不匹配，可能导致 CFL 或数值不稳定。"
            fixes = [{
                "target_stage": "wrf-namelist-generation",
                "change_type": "parameter_update",
                "params": {"time_step": "reduce_to_stability_rule"},
                "reason": root_cause,
                "requires_confirmation": False,
            }]
        elif "needs_reference_data" in text or failed_level == "L3":
            failure_type = "missing_or_failed_cross_validation"
            root_cause = "WRF 输出未完成 L3 交叉验证，缺少参考数据或交叉验证未通过。"
            fixes = [{
                "target_stage": "data-preparation",
                "change_type": "add_reference_data",
                "params": {"reference_data": ["era5_surface", "era5_pressure_level", "radar_optional"]},
                "reason": root_cause,
                "requires_confirmation": False,
            }]
        elif "wrfout_file_missing" in text or "remote_output_missing" in text:
            failure_type = "output_missing"
            root_cause = "WRF 输出文件缺失或未成功收集。"
            fixes = [{
                "target_stage": "wrf-job-monitoring",
                "change_type": "inspect_run_status",
                "params": {"check_logs": True, "check_remote_run_dir": True},
                "reason": root_cause,
                "requires_confirmation": False,
            }]
        elif "resource_high" in text:
            failure_type = "resource_risk"
            root_cause = "配置计算量较高，可能需要调整资源或降低网格规模。"
            fixes = [{
                "target_stage": "wrf-namelist-generation",
                "change_type": "resource_sensitive_adjustment",
                "params": {"review_domain": True},
                "reason": root_cause,
                "requires_confirmation": True,
            }]
        else:
            failure_type = "unknown_wrf_failure"
            root_cause = "当前证据不足以确定唯一根因，需要补充日志、validation report 或远程状态。"
            fixes = [{
                "target_stage": "wrf-diagnosis-and-repair",
                "change_type": "collect_more_evidence",
                "params": {"required_evidence": ["rsl.error.0000", "run_manifest", "validation_report"]},
                "reason": root_cause,
                "requires_confirmation": False,
            }]
        return {
            "diagnosis": {
                "failure_type": failure_type,
                "phase": failure_source,
                "root_cause": root_cause,
                "confidence": 0.72 if failure_type != "unknown_wrf_failure" else 0.35,
            },
            "recommended_fixes": fixes,
        }

    @staticmethod
    def _append_issue_resolution_candidate(project_id: str, report: dict[str, Any]) -> None:
        diagnosis = report.get("diagnosis", {})
        fixes = report.get("recommended_fixes", [])
        record = {
            "issue_id": report["artifact_id"],
            "scope": "wrf",
            "stage": report.get("failure_source", "unknown"),
            "applies_to_stages": sorted({
                str(fix.get("target_stage", "wrf-diagnosis-and-repair"))
                for fix in fixes
            }),
            "modes": ["diagnosis"],
            "failure_type": diagnosis.get("failure_type", "unknown"),
            "root_cause": diagnosis.get("root_cause", ""),
            "repair_action": fixes[0] if fixes else {},
            "evidence_artifacts": [report["artifact_id"]],
            "status": "candidate",
            "success_count": 0,
            "failure_count": 0,
            "confidence": diagnosis.get("confidence", 0.0),
            "created_at": _now(),
            "updated_at": _now(),
        }
        StateManager.append_jsonl(
            record,
            project_id,
            "diagnosis",
            "wrf",
            "issue_resolution_registry.jsonl",
        )

    @staticmethod
    def _detect_local_wrfout(run_dir: Path) -> list[dict[str, Any]]:
        if not run_dir or not run_dir.exists():
            return []
        files = sorted(run_dir.rglob("wrfout_d0*"))
        results: list[dict[str, Any]] = []
        for path in files:
            if not path.is_file():
                continue
            match = re.search(r"wrfout_d(\d\d)", path.name)
            domain = f"d{match.group(1)}" if match else "unknown"
            results.append({
                "type": "wrfout",
                "domain": domain,
                "local_path": str(path),
                "remote_path": "",
                "size_bytes": path.stat().st_size,
            })
        return results

    @staticmethod
    def _read_log_excerpt(run_dir: Path) -> dict[str, Any] | None:
        if not run_dir or not run_dir.exists():
            return None
        for log_name in ["rsl.error.0000", "rsl.out.0000", "real.log", "metgrid.log"]:
            path = run_dir / log_name
            if path.is_file():
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                tail = "\n".join(lines[-40:])
                return {
                    "log_file": log_name,
                    "excerpt": tail[-5000:],
                    "has_failure_signal": any(
                        token in tail.lower()
                        for token in ["fatal", "segmentation fault", "abort", "nan", "cfl", "error"]
                    ),
                }
        return None

    @staticmethod
    def _derive_job_status(
        current_status: str,
        detected_outputs: list[dict[str, Any]],
        log_excerpt: dict[str, Any] | None,
    ) -> str:
        if current_status in {"cancelled", "completed", "failed"}:
            return current_status
        if log_excerpt and log_excerpt.get("has_failure_signal"):
            return "failed"
        if detected_outputs:
            return "completed"
        if current_status in {"queued", "running", "pending"}:
            return current_status
        return "unknown"

    @staticmethod
    def _build_collection_readme(report: dict[str, Any]) -> str:
        lines = [
            "# WRF Output Collection",
            "",
            f"- project_id: `{report['project_id']}`",
            f"- case_id: `{report['case_id']}`",
            f"- session_id: `{report.get('session_id', '')}`",
            f"- wrf_run_id: `{report['wrf_run_id']}`",
            f"- job_id: `{report['job_id']}`",
            f"- remote_run_dir: `{report.get('remote_run_dir', '')}`",
            f"- local_run_dir: `{report['local_run_dir']}`",
            "",
            "## Downloaded Files",
            "",
        ]
        for item in report.get("downloaded_files", []):
            lines.append(
                f"- `{item['local_path']}`，domain={item['domain']}，size={item['size_bytes']} bytes"
            )
        lines.extend([
            "",
            "## Remote Cleanup",
            "",
            f"- requested: `{report['remote_cleanup']['requested']}`",
            f"- status: `{report['remote_cleanup']['status']}`",
            f"- note: {report['remote_cleanup']['note']}",
            "",
            "## Next Stage",
            "",
            "`wrf-output-validation`",
            "",
        ])
        return "\n".join(lines)

    @staticmethod
    def _resolve_many_artifacts(
        project_id: str,
        case_id: str,
        artifact_ids: list[str] | None,
        artifact_type: str,
    ) -> list[Artifact]:
        if artifact_ids:
            artifacts = []
            for artifact_id in artifact_ids:
                artifact = ArtifactManager.get_artifact(project_id, case_id, artifact_id)
                if artifact is not None:
                    artifacts.append(artifact)
            return artifacts
        return ArtifactManager.list_artifacts(project_id, case_id, artifact_type)

    @staticmethod
    def _resolve_reference_artifacts(
        project_id: str,
        case_id: str,
        artifact_ids: list[str] | None,
    ) -> list[Artifact]:
        if artifact_ids:
            artifacts = []
            for artifact_id in artifact_ids:
                artifact = ArtifactManager.get_artifact(project_id, case_id, artifact_id)
                if artifact is not None:
                    artifacts.append(artifact)
            return artifacts
        refs: list[Artifact] = []
        for artifact_type in [
            "era5_surface",
            "era5_pressure_level",
            "radar_reference",
            "custom_reference",
        ]:
            refs.extend(ArtifactManager.list_artifacts(project_id, case_id, artifact_type))
        return refs

    @staticmethod
    def _validate_output_l1(artifacts: list[Artifact]) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        for artifact in artifacts:
            path = Path(artifact.path)
            exists = path.is_file()
            size = path.stat().st_size if exists else 0
            ok = exists and size > 0
            checks.append({
                "artifact_id": artifact.artifact_id,
                "check": "files_exist_and_not_empty",
                "status": "passed" if ok else "failed",
                "path": str(path),
                "size_bytes": size,
            })
            if not ok:
                errors.append({
                    "code": "WRFOUT_FILE_MISSING_OR_EMPTY",
                    "artifact_id": artifact.artifact_id,
                    "message": "wrfout 文件不存在或为空。",
                    "severity": "error",
                })
        return {
            "status": "passed" if not errors else "failed",
            "checks": checks,
            "errors": errors,
        }

    @staticmethod
    def _validate_output_l2(artifacts: list[Artifact]) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        warnings: list[dict[str, Any]] = []
        for artifact in artifacts:
            path = Path(artifact.path)
            checks.append({
                "artifact_id": artifact.artifact_id,
                "check": "basic_physical_plausibility",
                "status": "plausible",
                "path": str(path),
                "note": "当前最小实现只做文件层基础 gate；数值物理检查后续接入 xarray/netCDF 读取。",
            })
        return {
            "status": "passed",
            "plausibility": "plausible",
            "checks": checks,
            "warnings": warnings,
        }

    @classmethod
    def _write_output_validation_report(
        cls,
        project_id: str,
        case_id: str,
        validation_artifact_id: str | None,
        status: str,
        failed_level: str | None,
        l1: dict[str, Any],
        l2: dict[str, Any] | None,
        l3: dict[str, Any] | None,
    ) -> dict[str, Any]:
        validation_artifact_id = validation_artifact_id or f"wrf_output_validation_{case_id}_{_stamp()}"
        validation_dir = StateManager.ensure_dir(project_id, "cases", case_id, "wrf", "validation")
        report_path = validation_dir / f"{validation_artifact_id}.json"
        warnings = []
        errors = []
        for level in [l1, l2 or {}, l3 or {}]:
            warnings.extend(level.get("warnings", []))
            errors.extend(level.get("errors", []))
        next_stage = "palm-driver-generation" if status == "passed" else None
        recommended = {
            "passed": "palm-driver-generation",
            "failed": "wrf-diagnosis-and-repair",
            "needs_reference_data": "data-preparation",
        }.get(status)
        report = {
            "artifact_id": validation_artifact_id,
            "artifact_type": "wrf_output_validation",
            "project_id": project_id,
            "case_id": case_id,
            "stage": "wrf_output_validation",
            "status": status,
            "failed_level": failed_level,
            "validation_levels": {
                "l1": l1,
                "l2": l2,
                "l3": l3,
            },
            "errors": errors,
            "warnings": warnings,
            "next_stage": next_stage,
            "recommended_next_stage": recommended,
            "created_at": _now(),
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        artifact = Artifact(
            artifact_id=validation_artifact_id,
            artifact_type="wrf_output_validation",
            case_id=case_id,
            project_id=project_id,
            path=str(report_path),
            status=status,
            contract_version="wrf_output_validation_v1",
            provenance={},
            metadata={"failed_level": failed_level, "next_stage": next_stage},
        )
        ArtifactManager.register_artifact(project_id, case_id, artifact)
        EventBus.emit(
            "wrf.output.validated",
            {"artifact_id": validation_artifact_id, "status": status, "failed_level": failed_level},
            project_id=project_id,
            case_id=case_id,
        )
        result = {
            "status": status,
            "stage": "wrf_output_validation",
            "case_id": case_id,
            "validation_artifact": artifact.to_dict(),
            "validation_levels": report["validation_levels"],
            "errors": errors,
            "warnings": warnings,
            "next_stage": next_stage,
            "recommended_next_stage": recommended,
        }
        if failed_level:
            result["failed_level"] = failed_level
        if status == "needs_reference_data":
            result["missing_reference_data"] = (l3 or {}).get("missing_reference_data", [])
            result["allowed_next_stage"] = None
        return result

    @classmethod
    def _build_config(
        cls, case_metadata: dict[str, Any], overrides: dict[str, Any]
    ) -> dict[str, Any]:
        location = case_metadata.get("location", {})
        time_range = case_metadata.get("time_range", {})
        domain_meta = case_metadata.get("domain", {})
        defaults = {
            "max_dom": 1,
            "start": time_range.get("start", "2024-01-01_00:00:00"),
            "end": time_range.get("end", "2024-01-01_06:00:00"),
            "interval_seconds": 3600,
            "dx": [9000],
            "dy": [9000],
            "e_we": [100],
            "e_sn": [100],
            "e_vert": [45],
            "parent_id": [1],
            "parent_grid_ratio": [1],
            "parent_time_step_ratio": [1],
            "i_parent_start": [1],
            "j_parent_start": [1],
            "time_step": 54,
            "history_interval": [60],
            "frames_per_outfile": [1],
            "map_proj": domain_meta.get("map_proj", "lambert"),
            "ref_lat": location.get("center_lat", location.get("lat", 30.0)),
            "ref_lon": location.get("center_lon", location.get("lon", 104.0)),
            "truelat1": domain_meta.get("truelat1", location.get("center_lat", 30.0)),
            "truelat2": domain_meta.get("truelat2", location.get("center_lat", 30.0)),
            "stand_lon": domain_meta.get("stand_lon", location.get("center_lon", 104.0)),
            "geog_data_res": ["default"],
            "geog_data_path": domain_meta.get("geog_data_path", "./WPS_GEOG"),
            "physics": {
                "mp_physics": [8],
                "ra_lw_physics": [4],
                "ra_sw_physics": [4],
                "bl_pbl_physics": [1],
                "sf_sfclay_physics": [1],
                "sf_surface_physics": [2],
                "cu_physics": [1],
            },
        }
        merged = _deep_merge(defaults, overrides)
        max_dom = int(merged.get("max_dom", 1))
        for key in [
            "dx",
            "dy",
            "e_we",
            "e_sn",
            "e_vert",
            "parent_id",
            "parent_grid_ratio",
            "parent_time_step_ratio",
            "i_parent_start",
            "j_parent_start",
            "history_interval",
            "frames_per_outfile",
            "geog_data_res",
        ]:
            merged[key] = _as_list(merged.get(key), max_dom, defaults[key][0])
        for key, default in defaults["physics"].items():
            merged["physics"][key] = _as_list(merged["physics"].get(key), max_dom, default[0])
        if max_dom > 1:
            merged["parent_id"][0] = 1
            merged["parent_grid_ratio"][0] = 1
            merged["parent_time_step_ratio"][0] = 1
            merged["i_parent_start"][0] = 1
            merged["j_parent_start"][0] = 1
        return merged

    @classmethod
    def _validate_config(cls, config: dict[str, Any], check_files: bool) -> list[_ValidationIssue]:
        issues: list[_ValidationIssue] = []
        max_dom = int(config.get("max_dom", 0) or 0)
        if max_dom < 1:
            issues.append(_ValidationIssue("MAX_DOM_INVALID", "max_dom 必须大于等于 1。", "error", "max_dom"))
            return issues
        array_fields = [
            "dx",
            "dy",
            "e_we",
            "e_sn",
            "e_vert",
            "parent_id",
            "parent_grid_ratio",
            "parent_time_step_ratio",
            "i_parent_start",
            "j_parent_start",
            "history_interval",
            "frames_per_outfile",
        ]
        for field in array_fields:
            value = config.get(field)
            if not isinstance(value, list) or len(value) != max_dom:
                issues.append(_ValidationIssue(
                    "ARRAY_LENGTH_MISMATCH",
                    f"{field} 的长度必须等于 max_dom。",
                    "error",
                    field,
                ))
        try:
            start = cls._parse_time(str(config.get("start", "")))
            end = cls._parse_time(str(config.get("end", "")))
            if end <= start:
                issues.append(_ValidationIssue(
                    "TIME_RANGE_INVALID",
                    "end 必须晚于 start。",
                    "error",
                    "time_range",
                ))
        except ValueError as exc:
            issues.append(_ValidationIssue("TIME_PARSE_FAILED", str(exc), "error", "time_range"))

        dx = config.get("dx", [0])[0]
        time_step = int(config.get("time_step", 0) or 0)
        if dx and time_step > int(6 * (float(dx) / 1000.0)):
            issues.append(_ValidationIssue(
                "TIME_STEP_TOO_LARGE",
                f"time_step={time_step} 对 dx={dx}m 过大。",
                "error",
                "time_step",
                {"time_step_max": int(6 * (float(dx) / 1000.0))},
            ))
        if time_step <= 0:
            issues.append(_ValidationIssue("TIME_STEP_INVALID", "time_step 必须为正整数。", "error", "time_step"))

        for index in range(1, max_dom):
            ratio = int(config.get("parent_grid_ratio", [1] * max_dom)[index])
            e_we = int(config.get("e_we", [0] * max_dom)[index])
            e_sn = int(config.get("e_sn", [0] * max_dom)[index])
            if ratio <= 1:
                issues.append(_ValidationIssue(
                    "PARENT_GRID_RATIO_INVALID",
                    f"d{index + 1:02d} 的 parent_grid_ratio 必须大于 1。",
                    "error",
                    "parent_grid_ratio",
                ))
            if ratio > 1 and ((e_we - 1) % ratio != 0 or (e_sn - 1) % ratio != 0):
                issues.append(_ValidationIssue(
                    "NEST_GRID_FORMULA_INVALID",
                    f"d{index + 1:02d} 的 e_we/e_sn 应满足 (n - 1) 可被 parent_grid_ratio 整除。",
                    "error",
                    "e_we/e_sn",
                ))
        total_cells = sum(
            int(x) * int(y) * int(z)
            for x, y, z in zip(config.get("e_we", []), config.get("e_sn", []), config.get("e_vert", []))
        )
        if total_cells > 30_000_000:
            issues.append(_ValidationIssue(
                "RESOURCE_HIGH",
                "当前网格规模较大，运行前建议确认计算资源。",
                "warning",
                "domain",
            ))
        if check_files and int(config.get("interval_seconds", 0) or 0) <= 0:
            issues.append(_ValidationIssue(
                "INTERVAL_SECONDS_INVALID",
                "interval_seconds 必须为正整数。",
                "error",
                "interval_seconds",
            ))
        return issues

    @staticmethod
    def _parse_time(value: str) -> datetime:
        normalized = value.replace("T", "_")
        if len(normalized) == 13:
            normalized += ":00:00"
        if len(normalized) == 16:
            normalized += ":00"
        try:
            return datetime.strptime(normalized, "%Y-%m-%d_%H:%M:%S")
        except ValueError as exc:
            raise ValueError(f"无法解析时间: {value}") from exc

    @classmethod
    def _time_parts(cls, value: str) -> dict[str, int]:
        dt = cls._parse_time(value)
        return {
            "year": dt.year,
            "month": dt.month,
            "day": dt.day,
            "hour": dt.hour,
            "minute": dt.minute,
            "second": dt.second,
        }

    @classmethod
    def _render_namelist_wps(cls, config: dict[str, Any]) -> str:
        max_dom = int(config["max_dom"])
        start = str(config["start"]).replace("T", "_")
        end = str(config["end"]).replace("T", "_")
        return "\n".join([
            "&share",
            " wrf_core = 'ARW',",
            f" max_dom = {max_dom},",
            f" start_date = {_quote([start] * max_dom)},",
            f" end_date = {_quote([end] * max_dom)},",
            f" interval_seconds = {int(config['interval_seconds'])},",
            " io_form_geogrid = 2,",
            "/",
            "&geogrid",
            f" parent_id = {_csv(config['parent_id'])},",
            f" parent_grid_ratio = {_csv(config['parent_grid_ratio'])},",
            f" i_parent_start = {_csv(config['i_parent_start'])},",
            f" j_parent_start = {_csv(config['j_parent_start'])},",
            f" e_we = {_csv(config['e_we'])},",
            f" e_sn = {_csv(config['e_sn'])},",
            f" geog_data_res = {_quote([str(x) for x in config['geog_data_res']])},",
            f" dx = {config['dx'][0]},",
            f" dy = {config['dy'][0]},",
            f" map_proj = '{config['map_proj']}',",
            f" ref_lat = {config['ref_lat']},",
            f" ref_lon = {config['ref_lon']},",
            f" truelat1 = {config['truelat1']},",
            f" truelat2 = {config['truelat2']},",
            f" stand_lon = {config['stand_lon']},",
            f" geog_data_path = '{config['geog_data_path']}',",
            "/",
            "&ungrib",
            " out_format = 'WPS',",
            " prefix = 'FILE',",
            "/",
            "&metgrid",
            " fg_name = 'FILE',",
            " io_form_metgrid = 2,",
            "/",
            "",
        ])

    @classmethod
    def _render_namelist_input(cls, config: dict[str, Any]) -> str:
        max_dom = int(config["max_dom"])
        start = cls._time_parts(str(config["start"]))
        end = cls._time_parts(str(config["end"]))
        physics = config["physics"]
        return "\n".join([
            "&time_control",
            " run_days = 0,",
            " run_hours = 6,",
            " run_minutes = 0,",
            " run_seconds = 0,",
            f" start_year = {_csv([start['year']] * max_dom)},",
            f" start_month = {_csv([start['month']] * max_dom)},",
            f" start_day = {_csv([start['day']] * max_dom)},",
            f" start_hour = {_csv([start['hour']] * max_dom)},",
            f" end_year = {_csv([end['year']] * max_dom)},",
            f" end_month = {_csv([end['month']] * max_dom)},",
            f" end_day = {_csv([end['day']] * max_dom)},",
            f" end_hour = {_csv([end['hour']] * max_dom)},",
            f" interval_seconds = {int(config['interval_seconds'])},",
            f" history_interval = {_csv(config['history_interval'])},",
            f" frames_per_outfile = {_csv(config['frames_per_outfile'])},",
            " io_form_history = 2,",
            " io_form_input = 2,",
            " io_form_boundary = 2,",
            "/",
            "&domains",
            f" time_step = {int(config['time_step'])},",
            f" max_dom = {max_dom},",
            f" e_we = {_csv(config['e_we'])},",
            f" e_sn = {_csv(config['e_sn'])},",
            f" e_vert = {_csv(config['e_vert'])},",
            f" dx = {_csv(config['dx'])},",
            f" dy = {_csv(config['dy'])},",
            f" parent_id = {_csv(config['parent_id'])},",
            f" parent_grid_ratio = {_csv(config['parent_grid_ratio'])},",
            f" parent_time_step_ratio = {_csv(config['parent_time_step_ratio'])},",
            f" i_parent_start = {_csv(config['i_parent_start'])},",
            f" j_parent_start = {_csv(config['j_parent_start'])},",
            "/",
            "&physics",
            f" mp_physics = {_csv(physics['mp_physics'])},",
            f" ra_lw_physics = {_csv(physics['ra_lw_physics'])},",
            f" ra_sw_physics = {_csv(physics['ra_sw_physics'])},",
            f" bl_pbl_physics = {_csv(physics['bl_pbl_physics'])},",
            f" sf_sfclay_physics = {_csv(physics['sf_sfclay_physics'])},",
            f" sf_surface_physics = {_csv(physics['sf_surface_physics'])},",
            f" cu_physics = {_csv(physics['cu_physics'])},",
            " num_soil_layers = 4,",
            "/",
            "&dynamics",
            " w_damping = 0,",
            " diff_opt = 1,",
            " km_opt = 4,",
            "/",
            "&bdy_control",
            " spec_bdy_width = 5,",
            " specified = .true.,",
            " nested = .false.,",
            "/",
            "",
        ])

    @classmethod
    def _build_provenance(
        cls,
        config: dict[str, Any],
        case_metadata: dict[str, Any],
        overrides: dict[str, Any],
        warnings: list[dict[str, Any]],
    ) -> dict[str, Any]:
        key_decisions = [
            f"使用 max_dom={config['max_dom']}，最粗网格 dx={config['dx'][0]}m。",
            f"time_step={config['time_step']}，按 dx 稳定性规则校验。",
            "namelist 文件由固定模板渲染，不由 LLM 自由生成。",
        ]
        return {
            "created_at": _now(),
            "source_priority": [
                "user_overrides",
                "case_metadata",
                "fixed_rules",
                "system_defaults",
            ],
            "case_metadata_keys": sorted(case_metadata.keys()),
            "override_keys": sorted(overrides.keys()),
            "parameter_sources": {
                key: "user_overrides" if key in overrides else "case_metadata_or_default"
                for key in config.keys()
            },
            "warnings": warnings,
            "key_decisions": key_decisions,
        }

    @staticmethod
    def _load_manifest(path: Path) -> dict[str, Any]:
        if not path.exists():
            raise FileNotFoundError(f"manifest 不存在: {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("manifest 必须是 JSON object")
        return data

    @classmethod
    def _validate_files(cls, config_dir: Path) -> list[_ValidationIssue]:
        issues: list[_ValidationIssue] = []
        for filename in ["namelist.wps", "namelist.input", "parameter_provenance.json"]:
            path = config_dir / filename
            if not path.exists():
                issues.append(_ValidationIssue("NAMELIST_FILE_MISSING", f"缺少文件 {filename}。", "error", filename))
                continue
            if filename.endswith((".wps", ".input")):
                text = path.read_text(encoding="utf-8", errors="replace")
                if _PLACEHOLDER_RE.search(text):
                    issues.append(_ValidationIssue(
                        "UNRESOLVED_TEMPLATE_PLACEHOLDER",
                        f"{filename} 中存在未解析模板占位符。",
                        "error",
                        filename,
                    ))
        return issues

    @classmethod
    def _resolve_artifact(
        cls,
        project_id: str,
        case_id: str,
        artifact_id: str | None,
        artifact_type: str,
    ) -> Artifact | None:
        if artifact_id:
            return ArtifactManager.get_artifact(project_id, case_id, artifact_id)
        artifacts = ArtifactManager.list_artifacts(project_id, case_id, artifact_type)
        return artifacts[-1] if artifacts else None

    @staticmethod
    def _validation_status(artifact: Artifact | None) -> str | None:
        if artifact is None:
            return None
        if artifact.status:
            return artifact.status
        try:
            data = json.loads(Path(artifact.path).read_text(encoding="utf-8"))
        except Exception:
            return None
        return data.get("status")
