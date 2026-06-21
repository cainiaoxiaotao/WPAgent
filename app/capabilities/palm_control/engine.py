"""Deterministic PALM capability engine."""

from __future__ import annotations

import json
import re
import shutil
import uuid
from copy import deepcopy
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


def _deep_merge(base: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


class PalmControlEngine:
    """PALM stage implementation behind LLM-visible control tools."""

    @classmethod
    def generate_drivers(
        cls,
        project_id: str,
        case_id: str,
        backend: str = "palmpy_wrf4palm",
        config: dict[str, Any] | None = None,
        artifact_id: str | None = None,
        version: str = "v1",
    ) -> dict[str, Any]:
        case = CaseManager.get_case(project_id, case_id)
        if case is None:
            return {"status": "not_found", "case": None}
        backend_registry = {
            "palmpy": ["static_driver"],
            "wrf4palm": ["dynamic_driver"],
            "palmpy_wrf4palm": ["static_driver", "dynamic_driver"],
        }
        if backend not in backend_registry:
            return {
                "status": "palm_driver_generation_error",
                "error_type": "unsupported_backend",
                "supported_backends": sorted(backend_registry),
            }
        artifact_id = artifact_id or f"palm_drivers_{case_id}_{version}"
        driver_dir = StateManager.ensure_dir(project_id, "cases", case_id, "palm", "drivers", version)
        cfg = cls._build_driver_config(case.metadata, config or {}, backend)
        artifacts: list[dict[str, Any]] = []
        files: list[str] = []
        for driver_type in backend_registry[backend]:
            filename = "static_driver.nc" if driver_type == "static_driver" else "dynamic_driver.nc"
            path = driver_dir / filename
            path.write_text(
                json.dumps({
                    "driver_type": driver_type,
                    "backend": backend,
                    "config": cfg,
                    "note": "placeholder driver manifest; real backend output should replace this file",
                }, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            files.append(filename)
            child = Artifact(
                artifact_id=f"{artifact_id}_{driver_type}",
                artifact_type=driver_type,
                case_id=case_id,
                project_id=project_id,
                path=str(path),
                status="available",
                contract_version="palm_driver_contract_v1",
                provenance={"backend": backend},
                metadata={"driver_type": driver_type, "version": version},
            )
            ArtifactManager.register_artifact(project_id, case_id, child)
            artifacts.append(child.to_dict())

        manifest = {
            "artifact_id": artifact_id,
            "artifact_type": "palm_driver_bundle",
            "project_id": project_id,
            "case_id": case_id,
            "stage": "palm_driver_generation",
            "backend": backend,
            "backend_registry": sorted(backend_registry),
            "driver_dir": str(driver_dir),
            "files": files,
            "config": cfg,
            "created_at": _now(),
        }
        manifest_path = driver_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        bundle = Artifact(
            artifact_id=artifact_id,
            artifact_type="palm_driver_bundle",
            case_id=case_id,
            project_id=project_id,
            path=str(manifest_path),
            status="available",
            contract_version="palm_driver_bundle_v1",
            provenance={"backend": backend},
            metadata={"driver_dir": str(driver_dir), "version": version},
        )
        ArtifactManager.register_artifact(project_id, case_id, bundle)
        EventBus.emit(
            "palm.drivers.generated",
            {"artifact_id": artifact_id, "backend": backend},
            project_id=project_id,
            case_id=case_id,
        )
        return {
            "status": "ready",
            "stage": "palm_driver_generation",
            "case_id": case_id,
            "driver_bundle": bundle.to_dict(),
            "artifacts": artifacts,
            "backend": backend,
            "next_stage": "palm-namelist-generation",
        }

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
        cfg = cls._build_palm_config(case.metadata, config or {})
        errors = cls._validate_palm_config(cfg)
        if errors:
            return {
                "status": "palm_namelist_generation_error",
                "stage": "palm_namelist_generation",
                "errors": errors,
                "recommended_next_stage": "palm-namelist-generation",
            }
        artifact_id = artifact_id or f"palm_namelist_{case_id}_{version}"
        config_dir = StateManager.ensure_dir(project_id, "cases", case_id, "palm", "config", version)
        p3d_text = cls._render_palm_p3d(cfg)
        p3d_path = config_dir / "palm_namelist.p3d"
        p3d_path.write_text(p3d_text, encoding="utf-8")
        provenance = {
            "created_at": _now(),
            "source_priority": ["user_overrides", "case_metadata", "system_defaults"],
            "override_keys": sorted((config or {}).keys()),
            "key_decisions": [
                f"PALM 网格 nx={cfg['nx']}，ny={cfg['ny']}，nz={cfg['nz']}。",
                f"PALM 分辨率 dx={cfg['dx']}m，dy={cfg['dy']}m，dz={cfg['dz']}m。",
                "PALM namelist 由固定模板渲染。",
            ],
        }
        (config_dir / "parameter_provenance.json").write_text(
            json.dumps(provenance, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        manifest = {
            "artifact_id": artifact_id,
            "artifact_type": "palm_namelist_config",
            "project_id": project_id,
            "case_id": case_id,
            "stage": "palm_namelist_generation",
            "config_dir": str(config_dir),
            "files": ["palm_namelist.p3d", "parameter_provenance.json"],
            "config": cfg,
            "created_at": _now(),
        }
        manifest_path = config_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        artifact = Artifact(
            artifact_id=artifact_id,
            artifact_type="palm_namelist_config",
            case_id=case_id,
            project_id=project_id,
            path=str(manifest_path),
            status="available",
            contract_version="palm_namelist_config_v1",
            provenance=provenance,
            metadata={"config_dir": str(config_dir), "version": version},
        )
        ArtifactManager.register_artifact(project_id, case_id, artifact)
        return {
            "status": "ready",
            "stage": "palm_namelist_generation",
            "case_id": case_id,
            "artifact": artifact.to_dict(),
            "config_dir": str(config_dir),
            "next_stage": "palm-namelist-validation",
        }

    @classmethod
    def validate_namelist(
        cls,
        project_id: str,
        case_id: str,
        namelist_artifact_id: str | None = None,
        validation_artifact_id: str | None = None,
    ) -> dict[str, Any]:
        artifact = cls._resolve_artifact(project_id, case_id, namelist_artifact_id, "palm_namelist_config")
        if artifact is None:
            return {
                "status": "failed",
                "stage": "palm_namelist_validation",
                "error_type": "artifact_missing",
                "recommended_next_stage": "palm-namelist-generation",
            }
        manifest = cls._load_json(Path(artifact.path))
        config_dir = Path(manifest.get("config_dir", Path(artifact.path).parent))
        errors = []
        warnings = []
        p3d_path = config_dir / "palm_namelist.p3d"
        if not p3d_path.is_file():
            errors.append({"code": "PALM_NAMELIST_MISSING", "message": "缺少 palm_namelist.p3d。", "severity": "error"})
        elif _PLACEHOLDER_RE.search(p3d_path.read_text(encoding="utf-8", errors="replace")):
            errors.append({"code": "UNRESOLVED_TEMPLATE_PLACEHOLDER", "message": "PALM namelist 中存在未解析占位符。", "severity": "error"})
        driver_bundle = ArtifactManager.list_artifacts(project_id, case_id, "palm_driver_bundle")
        if not driver_bundle:
            errors.append({"code": "PALM_DRIVER_BUNDLE_MISSING", "message": "缺少 PALM driver bundle。", "severity": "error"})
        cfg_errors = cls._validate_palm_config(manifest.get("config", {}))
        errors.extend(cfg_errors)
        status = "passed" if not errors else "failed"
        validation_artifact_id = validation_artifact_id or f"palm_namelist_validation_{case_id}_{_stamp()}"
        validation_dir = StateManager.ensure_dir(project_id, "cases", case_id, "palm", "validation")
        report_path = validation_dir / f"{validation_artifact_id}.json"
        report = {
            "artifact_id": validation_artifact_id,
            "artifact_type": "palm_namelist_validation",
            "project_id": project_id,
            "case_id": case_id,
            "stage": "palm_namelist_validation",
            "status": status,
            "source_artifact_id": artifact.artifact_id,
            "errors": errors,
            "warnings": warnings,
            "allowed_next_stage": "palm-execution" if status == "passed" else None,
            "recommended_next_stage": "palm-execution" if status == "passed" else "palm-namelist-generation",
            "created_at": _now(),
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        validation_artifact = Artifact(
            artifact_id=validation_artifact_id,
            artifact_type="palm_namelist_validation",
            case_id=case_id,
            project_id=project_id,
            path=str(report_path),
            status=status,
            contract_version="palm_namelist_validation_v1",
            provenance={"source_artifact_id": artifact.artifact_id},
            metadata={"allowed_next_stage": report["allowed_next_stage"]},
        )
        ArtifactManager.register_artifact(project_id, case_id, validation_artifact)
        return {
            "status": status,
            "stage": "palm_namelist_validation",
            "case_id": case_id,
            "validation_artifact": validation_artifact.to_dict(),
            "errors": errors,
            "warnings": warnings,
            "allowed_next_stage": report["allowed_next_stage"],
            "recommended_next_stage": report["recommended_next_stage"],
        }

    @classmethod
    def run_palm(
        cls,
        project_id: str,
        case_id: str,
        namelist_artifact_id: str | None = None,
        validation_artifact_id: str | None = None,
        run_id: str | None = None,
        submit: bool = False,
        scheduler: str = "manual",
    ) -> dict[str, Any]:
        namelist_artifact = cls._resolve_artifact(project_id, case_id, namelist_artifact_id, "palm_namelist_config")
        validation_artifact = cls._resolve_artifact(project_id, case_id, validation_artifact_id, "palm_namelist_validation")
        if validation_artifact is None or validation_artifact.status != "passed":
            return {
                "status": "blocked",
                "stage": "palm_execution",
                "error_type": "validation_not_passed",
                "recommended_next_stage": "palm-namelist-validation",
            }
        if namelist_artifact is None:
            return {
                "status": "blocked",
                "stage": "palm_execution",
                "error_type": "namelist_artifact_missing",
                "recommended_next_stage": "palm-namelist-generation",
            }
        run_id = run_id or f"palm_run_{_stamp()}_{uuid.uuid4().hex[:6]}"
        run_dir = StateManager.ensure_dir(project_id, "cases", case_id, "palm", "runs", run_id)
        remote_cfg = _load_remote_config()
        remote_case_root = build_remote_case_root(remote_cfg["workspace_root"], project_id, case_id)
        remote_run_dir = str(PurePosixPath(remote_case_root) / "palm" / "runs" / run_id)
        job_id = f"job_palm_{run_id}"
        manifest = {
            "run_id": run_id,
            "project_id": project_id,
            "case_id": case_id,
            "stage": "palm_execution",
            "submit_requested": submit,
            "submit_mode": "prepared_only",
            "scheduler": scheduler,
            "local_run_dir": str(run_dir),
            "remote_run_dir": remote_run_dir,
            "job_id": job_id,
            "namelist_artifact_id": namelist_artifact.artifact_id,
            "validation_artifact_id": validation_artifact.artifact_id,
            "created_at": _now(),
            "recovery_state": {"can_resume": True, "next_stage": "palm-job-monitoring", "requires_remote_submission": True},
        }
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        artifact = Artifact(
            artifact_id=f"palm_run_manifest_{run_id}",
            artifact_type="palm_run_manifest",
            case_id=case_id,
            project_id=project_id,
            path=str(manifest_path),
            status="available",
            contract_version="palm_run_manifest_v1",
            provenance={"namelist_artifact_id": namelist_artifact.artifact_id, "validation_artifact_id": validation_artifact.artifact_id},
            metadata={"run_id": run_id, "remote_run_dir": remote_run_dir},
        )
        ArtifactManager.register_artifact(project_id, case_id, artifact)
        job = Job(
            job_id=job_id,
            case_id=case_id,
            project_id=project_id,
            job_type="palm",
            status="pending",
            remote_ref=RemoteJobRef(
                remote_id=f"pending_{run_id}",
                ssh_alias=remote_cfg["ssh_alias"],
                remote_dir=remote_run_dir,
                status="pending",
            ),
            metadata={"run_id": run_id, "scheduler": scheduler, "run_manifest_artifact_id": artifact.artifact_id, "submit_mode": "prepared_only"},
        )
        JobManager.create_job(project_id, case_id, job)
        return {
            "status": "prepared",
            "stage": "palm_execution",
            "case_id": case_id,
            "run_id": run_id,
            "job": job.to_dict(),
            "run_manifest": artifact.to_dict(),
            "remote_run_dir": remote_run_dir,
            "next_stage": "palm-job-monitoring",
        }

    @classmethod
    def check_job(cls, project_id: str, case_id: str, job_id: str | None = None) -> dict[str, Any]:
        job = cls._resolve_job(project_id, case_id, job_id)
        if job is None:
            return {"status": "unknown", "stage": "palm_job_monitoring", "error_type": "job_context_missing"}
        manifest_artifact = cls._resolve_artifact(project_id, case_id, job.metadata.get("run_manifest_artifact_id"), "palm_run_manifest")
        manifest = cls._load_json(Path(manifest_artifact.path)) if manifest_artifact else {}
        run_dir = Path(manifest.get("local_run_dir", ""))
        outputs = cls._detect_palm_outputs(run_dir)
        log_excerpt = cls._read_palm_log(run_dir)
        status = cls._derive_job_status(job.status, outputs, log_excerpt)
        if status != job.status:
            JobManager.update_job_status(project_id, case_id, job.job_id, status)
            job = JobManager.get_job(project_id, case_id, job.job_id) or job
        artifact = cls._write_stage_report(
            project_id, case_id, "palm_job_monitoring", f"palm_job_monitoring_{job.job_id}_{_stamp()}",
            status, {"job": job.to_dict(), "detected_outputs": outputs, "log_excerpt": log_excerpt}
        )
        return {
            "status": status,
            "stage": "palm_job_monitoring",
            "case_id": case_id,
            "job": job.to_dict(),
            "monitoring_artifact": artifact.to_dict(),
            "detected_outputs": outputs,
            "next_stage": "palm-output-collection" if status == "completed" else None,
            "recommended_next_stage": "palm-diagnosis-and-repair" if status == "failed" else None,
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
        if job is None or job.status != "completed":
            return {
                "status": "palm_output_collection_error",
                "stage": "palm_output_collection",
                "error_type": "job_not_completed" if job else "job_context_missing",
                "recommended_next_stage": "palm-job-monitoring",
            }
        manifest_artifact = cls._resolve_artifact(project_id, case_id, job.metadata.get("run_manifest_artifact_id"), "palm_run_manifest")
        if manifest_artifact is None:
            return {"status": "palm_output_collection_error", "error_type": "run_manifest_missing"}
        manifest = cls._load_json(Path(manifest_artifact.path))
        run_id = manifest["run_id"]
        run_dir = StateManager.ensure_dir(project_id, "cases", case_id, "palm", "runs", run_id)
        outputs_dir = run_dir / "outputs"
        logs_dir = run_dir / "logs"
        outputs_dir.mkdir(parents=True, exist_ok=True)
        logs_dir.mkdir(parents=True, exist_ok=True)
        source_files = cls._detect_palm_outputs(run_dir)
        if not source_files:
            return {
                "status": "palm_output_collection_error",
                "error_type": "palm_output_missing",
                "message": "当前 run 目录中未找到 PALM 输出文件；真实远程下载应先通过 remote_control 完成。",
                "recommended_next_stage": "palm-diagnosis-and-repair",
            }
        artifacts: list[dict[str, Any]] = []
        downloaded_files: list[dict[str, Any]] = []
        for index, item in enumerate(source_files, 1):
            src = Path(item["local_path"])
            dst = outputs_dir / src.name
            if src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
            downloaded_files.append({"type": "palm_output", "local_path": str(dst.relative_to(run_dir)), "size_bytes": dst.stat().st_size, "checksum": None})
            artifact = Artifact(
                artifact_id=f"palm_output_{run_id}_{index:03d}",
                artifact_type="palm_output",
                case_id=case_id,
                project_id=project_id,
                path=str(dst),
                status="available",
                contract_version="palm_output_artifact_v1",
                provenance={"run_id": run_id, "job_id": job.job_id},
                metadata={"session_id": session_id or ""},
            )
            ArtifactManager.register_artifact(project_id, case_id, artifact)
            artifacts.append(artifact.to_dict())
        report = {
            "project_id": project_id,
            "case_id": case_id,
            "session_id": session_id or "",
            "palm_run_id": run_id,
            "job_id": job.job_id,
            "remote_run_dir": job.remote_ref.remote_dir if job.remote_ref else manifest.get("remote_run_dir", ""),
            "local_run_dir": str(run_dir),
            "downloaded_files": downloaded_files,
            "remote_cleanup": {
                "status": "pending",
                "requested": cleanup_remote_large_files,
                "note": "真实删除必须通过 remote_control.delete_remote_files 执行并记录结果。",
            },
            "created_at": _now(),
        }
        report_dir = run_dir / "diagnostics"
        report_dir.mkdir(parents=True, exist_ok=True)
        report_path = report_dir / "collection_report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        readme_path = run_dir / "README.md"
        readme_path.write_text(cls._build_collection_readme(report), encoding="utf-8")
        collection_artifact = Artifact(
            artifact_id=f"palm_output_collection_{run_id}",
            artifact_type="palm_output_collection",
            case_id=case_id,
            project_id=project_id,
            path=str(report_path),
            status="ready",
            contract_version="palm_output_collection_v1",
            provenance={"run_id": run_id, "job_id": job.job_id},
            metadata={"readme_path": str(readme_path)},
        )
        ArtifactManager.register_artifact(project_id, case_id, collection_artifact)
        return {
            "status": "ready",
            "stage": "palm_output_collection",
            "case_id": case_id,
            "run_id": run_id,
            "artifacts": artifacts,
            "collection_artifact": collection_artifact.to_dict(),
            "collection_report": str(report_path),
            "readme": str(readme_path),
            "remote_cleanup": report["remote_cleanup"],
            "next_stage": "palm-output-validation",
        }

    @classmethod
    def validate_output(
        cls,
        project_id: str,
        case_id: str,
        output_artifact_ids: list[str] | None = None,
        validation_artifact_id: str | None = None,
    ) -> dict[str, Any]:
        outputs = cls._resolve_many_artifacts(project_id, case_id, output_artifact_ids, "palm_output")
        l1 = cls._validate_file_artifacts(outputs, "PALM_OUTPUT_MISSING")
        l2 = {"status": "passed", "plausibility": "plausible", "checks": ["basic_file_gate"], "warnings": []} if l1["status"] == "passed" else None
        status = "passed" if l1["status"] == "passed" else "failed"
        failed_level = None if status == "passed" else "L1"
        validation_artifact_id = validation_artifact_id or f"palm_output_validation_{case_id}_{_stamp()}"
        artifact = cls._write_stage_report(
            project_id, case_id, "palm_output_validation", validation_artifact_id,
            status, {
                "validation_levels": {"l1": l1, "l2": l2},
                "failed_level": failed_level,
                "next_stage": "visualization-and-reporting" if status == "passed" else None,
                "recommended_next_stage": "palm-diagnosis-and-repair" if status == "failed" else "visualization-and-reporting",
            },
            artifact_type="palm_output_validation",
        )
        return {
            "status": status,
            "stage": "palm_output_validation",
            "case_id": case_id,
            "validation_artifact": artifact.to_dict(),
            "validation_levels": {"l1": l1, "l2": l2},
            "failed_level": failed_level,
            "next_stage": "visualization-and-reporting" if status == "passed" else None,
            "recommended_next_stage": "palm-diagnosis-and-repair" if status == "failed" else "visualization-and-reporting",
        }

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
        diagnosis_artifact_id = diagnosis_artifact_id or f"palm_diagnosis_{case_id}_{_stamp()}"
        artifact = cls._write_stage_report(
            project_id, case_id, "palm_diagnosis_and_repair", diagnosis_artifact_id,
            "diagnosed", {
                "failure_source": evidence["failure_source"],
                "evidence": evidence,
                "diagnosis": diagnosis["diagnosis"],
                "recommended_fixes": diagnosis["recommended_fixes"],
                "next_stage": "palm-retry-management",
            },
            artifact_type="palm_diagnosis",
        )
        cls._append_issue_resolution_candidate(project_id, artifact.artifact_id, diagnosis)
        return {
            "status": "diagnosed",
            "stage": "palm_diagnosis_and_repair",
            "case_id": case_id,
            "diagnosis_artifact": artifact.to_dict(),
            "diagnosis": diagnosis["diagnosis"],
            "recommended_fixes": diagnosis["recommended_fixes"],
            "next_stage": "palm-retry-management",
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
        diagnosis_artifact = cls._resolve_artifact(project_id, case_id, diagnosis_artifact_id, "palm_diagnosis")
        if diagnosis_artifact is None:
            return {"status": "blocked", "stage": "palm_retry_management", "error_type": "diagnosis_missing"}
        diagnosis_report = cls._load_json(Path(diagnosis_artifact.path))
        fixes = diagnosis_report.get("recommended_fixes", [])
        if not fixes:
            return {"status": "blocked", "stage": "palm_retry_management", "error_type": "no_recommended_fix"}
        attempts = ArtifactManager.list_artifacts(project_id, case_id, "palm_retry_plan")
        high_impact = any(fix.get("requires_confirmation") for fix in fixes)
        if (high_impact or len(attempts) >= max_attempts) and not user_confirmed:
            return {
                "status": "needs_confirmation",
                "stage": "palm_retry_management",
                "case_id": case_id,
                "questions": ["PALM 重试包含高影响修改或重试次数较多，需要用户确认。"],
                "next_stage": None,
            }
        retry_id = retry_id or f"palm_retry_{len(attempts) + 1:03d}_{_stamp()}"
        retry_from_stage = str(fixes[0].get("target_stage", "palm-namelist-generation"))
        retry_dir = StateManager.ensure_dir(project_id, "cases", case_id, "palm", "retries")
        plan_path = retry_dir / f"{retry_id}.json"
        plan = {
            "artifact_id": retry_id,
            "artifact_type": "palm_retry_plan",
            "project_id": project_id,
            "case_id": case_id,
            "stage": "palm_retry_management",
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
                "cannot_modify_wrf_outputs": True,
                "cannot_change_global_target": True,
            },
            "created_at": _now(),
        }
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        artifact = Artifact(
            artifact_id=retry_id,
            artifact_type="palm_retry_plan",
            case_id=case_id,
            project_id=project_id,
            path=str(plan_path),
            status="retry_planned",
            contract_version="palm_retry_plan_v1",
            provenance={"diagnosis_artifact_id": diagnosis_artifact.artifact_id},
            metadata={"retry_from_stage": retry_from_stage},
        )
        ArtifactManager.register_artifact(project_id, case_id, artifact)
        return {
            "status": "retry_planned",
            "stage": "palm_retry_management",
            "case_id": case_id,
            "retry_id": retry_id,
            "retry_from_stage": retry_from_stage,
            "retry_plan_artifact": artifact.to_dict(),
            "next_stage": retry_from_stage,
        }

    @staticmethod
    def _build_driver_config(case_metadata: dict[str, Any], overrides: dict[str, Any], backend: str) -> dict[str, Any]:
        defaults = {
            "backend": backend,
            "static_backend": "palmpy",
            "dynamic_backend": "wrf4palm",
            "requires_wrf_output_validation": True,
            "grid": {"nx": 50, "ny": 50, "nz": 40, "dx": 10.0, "dy": 10.0, "dz": 10.0},
        }
        return _deep_merge(defaults, overrides)

    @staticmethod
    def _build_palm_config(case_metadata: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
        time_range = case_metadata.get("time_range", {})
        defaults = {
            "origin_date_time": time_range.get("start", "2024-01-01 00:00:00 +00"),
            "end_time": 3600,
            "nx": 50,
            "ny": 50,
            "nz": 40,
            "dx": 10.0,
            "dy": 10.0,
            "dz": 10.0,
            "output_dt": 60.0,
            "data_output": ["u", "v", "w", "theta"],
            "surface_type": "read_from_file",
        }
        return _deep_merge(defaults, overrides)

    @staticmethod
    def _validate_palm_config(config: dict[str, Any]) -> list[dict[str, Any]]:
        errors: list[dict[str, Any]] = []
        for field in ["nx", "ny", "nz", "dx", "dy", "dz", "end_time", "output_dt"]:
            try:
                value = float(config.get(field, 0))
            except (TypeError, ValueError):
                value = 0
            if value <= 0:
                errors.append({"code": "PALM_CONFIG_INVALID", "field": field, "message": f"{field} 必须为正数。", "severity": "error"})
        return errors

    @staticmethod
    def _render_palm_p3d(config: dict[str, Any]) -> str:
        outputs = ", ".join(f"'{item}'" for item in config.get("data_output", []))
        return "\n".join([
            "&initialization_parameters",
            f" nx = {int(config['nx'])},",
            f" ny = {int(config['ny'])},",
            f" nz = {int(config['nz'])},",
            f" dx = {float(config['dx'])},",
            f" dy = {float(config['dy'])},",
            f" dz = {float(config['dz'])},",
            f" origin_date_time = '{config['origin_date_time']}',",
            "/",
            "&runtime_parameters",
            f" end_time = {float(config['end_time'])},",
            f" dt_data_output = {float(config['output_dt'])},",
            f" data_output = {outputs},",
            "/",
            "",
        ])

    @staticmethod
    def _resolve_artifact(project_id: str, case_id: str, artifact_id: str | None, artifact_type: str) -> Artifact | None:
        if artifact_id:
            return ArtifactManager.get_artifact(project_id, case_id, artifact_id)
        artifacts = ArtifactManager.list_artifacts(project_id, case_id, artifact_type)
        return artifacts[-1] if artifacts else None

    @staticmethod
    def _resolve_many_artifacts(project_id: str, case_id: str, artifact_ids: list[str] | None, artifact_type: str) -> list[Artifact]:
        if artifact_ids:
            return [
                artifact for artifact_id in artifact_ids
                if (artifact := ArtifactManager.get_artifact(project_id, case_id, artifact_id)) is not None
            ]
        return ArtifactManager.list_artifacts(project_id, case_id, artifact_type)

    @staticmethod
    def _resolve_job(project_id: str, case_id: str, job_id: str | None) -> Job | None:
        if job_id:
            return JobManager.get_job(project_id, case_id, job_id)
        jobs = [job for job in JobManager.list_jobs(project_id, case_id) if job.job_type == "palm"]
        return jobs[-1] if jobs else None

    @staticmethod
    def _load_json(path: Path) -> dict[str, Any]:
        if not path.exists():
            raise FileNotFoundError(f"manifest 不存在: {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON 内容必须是 object")
        return data

    @staticmethod
    def _detect_palm_outputs(run_dir: Path) -> list[dict[str, Any]]:
        if not run_dir or not run_dir.exists():
            return []
        files = []
        for pattern in ["*.nc", "*.netcdf", "*_3d*", "*_2d*", "*_pr*"]:
            files.extend(run_dir.rglob(pattern))
        results = []
        seen = set()
        for path in sorted(files):
            if not path.is_file() or path in seen:
                continue
            seen.add(path)
            results.append({"type": "palm_output", "local_path": str(path), "size_bytes": path.stat().st_size})
        return results

    @staticmethod
    def _read_palm_log(run_dir: Path) -> dict[str, Any] | None:
        if not run_dir or not run_dir.exists():
            return None
        for pattern in ["*.log", "*palm*", "RUN_CONTROL"]:
            for path in run_dir.rglob(pattern):
                if path.is_file():
                    text = path.read_text(encoding="utf-8", errors="replace")[-5000:]
                    return {
                        "log_file": str(path),
                        "excerpt": text,
                        "has_failure_signal": any(token in text.lower() for token in ["error", "fatal", "abort", "nan", "failed"]),
                    }
        return None

    @staticmethod
    def _derive_job_status(current_status: str, outputs: list[dict[str, Any]], log_excerpt: dict[str, Any] | None) -> str:
        if current_status in {"cancelled", "completed", "failed"}:
            return current_status
        if log_excerpt and log_excerpt.get("has_failure_signal"):
            return "failed"
        if outputs:
            return "completed"
        if current_status in {"queued", "running", "pending"}:
            return current_status
        return "unknown"

    @staticmethod
    def _validate_file_artifacts(artifacts: list[Artifact], missing_code: str) -> dict[str, Any]:
        if not artifacts:
            return {"status": "failed", "checks": [], "errors": [{"code": missing_code, "message": "未找到输出 artifact。", "severity": "error"}]}
        checks = []
        errors = []
        for artifact in artifacts:
            path = Path(artifact.path)
            exists = path.is_file()
            size = path.stat().st_size if exists else 0
            ok = exists and size > 0
            checks.append({"artifact_id": artifact.artifact_id, "status": "passed" if ok else "failed", "path": str(path), "size_bytes": size})
            if not ok:
                errors.append({"code": missing_code, "artifact_id": artifact.artifact_id, "message": "文件不存在或为空。", "severity": "error"})
        return {"status": "passed" if not errors else "failed", "checks": checks, "errors": errors}

    @staticmethod
    def _build_collection_readme(report: dict[str, Any]) -> str:
        lines = [
            "# PALM Output Collection",
            "",
            f"- project_id: `{report['project_id']}`",
            f"- case_id: `{report['case_id']}`",
            f"- session_id: `{report.get('session_id', '')}`",
            f"- palm_run_id: `{report['palm_run_id']}`",
            f"- job_id: `{report['job_id']}`",
            f"- remote_run_dir: `{report.get('remote_run_dir', '')}`",
            f"- local_run_dir: `{report['local_run_dir']}`",
            "",
            "## Downloaded Files",
        ]
        for item in report.get("downloaded_files", []):
            lines.append(f"- `{item['local_path']}`，size={item['size_bytes']} bytes")
        lines.extend(["", "## Next Stage", "", "`palm-output-validation`", ""])
        return "\n".join(lines)

    @classmethod
    def _write_stage_report(
        cls,
        project_id: str,
        case_id: str,
        stage: str,
        artifact_id: str,
        status: str,
        payload: dict[str, Any],
        artifact_type: str | None = None,
    ) -> Artifact:
        folder_name = stage.replace("-", "_")
        report_dir = StateManager.ensure_dir(project_id, "cases", case_id, "palm", "validation" if "validation" in stage else "diagnostics", folder_name)
        report_path = report_dir / f"{artifact_id}.json"
        report = {
            "artifact_id": artifact_id,
            "artifact_type": artifact_type or stage,
            "project_id": project_id,
            "case_id": case_id,
            "stage": stage,
            "status": status,
            "created_at": _now(),
            **payload,
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        artifact = Artifact(
            artifact_id=artifact_id,
            artifact_type=artifact_type or stage,
            case_id=case_id,
            project_id=project_id,
            path=str(report_path),
            status=status,
            contract_version=f"{artifact_type or stage}_v1",
            provenance={},
            metadata={},
        )
        ArtifactManager.register_artifact(project_id, case_id, artifact)
        return artifact

    @classmethod
    def _collect_failure_evidence(
        cls, project_id: str, case_id: str, failure_source: str | None, error_summary: dict[str, Any]
    ) -> dict[str, Any]:
        artifacts = ArtifactManager.list_artifacts(project_id, case_id)
        latest_report = {}
        latest_artifact = None
        for artifact in reversed(artifacts):
            if artifact.artifact_type in {"palm_namelist_validation", "palm_output_validation"}:
                latest_artifact = artifact
                try:
                    latest_report = cls._load_json(Path(artifact.path))
                except Exception:
                    latest_report = {}
                break
        return {
            "failure_source": failure_source or latest_report.get("stage", "unknown"),
            "error_summary": error_summary or {
                "message": "; ".join(str(item.get("message", item.get("code", ""))) for item in latest_report.get("errors", [])[:3]),
                "failed_level": latest_report.get("failed_level"),
            },
            "latest_artifact_id": latest_artifact.artifact_id if latest_artifact else None,
            "latest_report": latest_report,
        }

    @staticmethod
    def _build_diagnosis(evidence: dict[str, Any]) -> dict[str, Any]:
        text = json.dumps(evidence, ensure_ascii=False).lower()
        source = evidence.get("failure_source", "unknown")
        if "driver" in text:
            failure_type = "driver_generation_or_binding_failed"
            root_cause = "PALM static/dynamic driver 缺失或与 PALM 配置不一致。"
            target_stage = "palm-driver-generation"
        elif "namelist" in text:
            failure_type = "palm_namelist_invalid"
            root_cause = "PALM namelist 配置缺失、未通过规则校验或缺少 driver。"
            target_stage = "palm-namelist-generation"
        elif "output" in text or "missing" in text:
            failure_type = "palm_output_missing_or_invalid"
            root_cause = "PALM 输出缺失或文件层验证失败。"
            target_stage = "palm-job-monitoring"
        else:
            failure_type = "unknown_palm_failure"
            root_cause = "当前证据不足以确定 PALM 失败根因。"
            target_stage = "palm-diagnosis-and-repair"
        return {
            "diagnosis": {
                "failure_type": failure_type,
                "phase": source,
                "root_cause": root_cause,
                "confidence": 0.7 if failure_type != "unknown_palm_failure" else 0.35,
            },
            "recommended_fixes": [{
                "target_stage": target_stage,
                "change_type": "repair_or_collect_evidence",
                "params": {"review_stage": target_stage},
                "reason": root_cause,
                "requires_confirmation": False,
            }],
        }

    @staticmethod
    def _append_issue_resolution_candidate(project_id: str, artifact_id: str, diagnosis: dict[str, Any]) -> None:
        record = {
            "issue_id": artifact_id,
            "scope": "palm",
            "stage": diagnosis["diagnosis"].get("phase", "unknown"),
            "applies_to_stages": [diagnosis["recommended_fixes"][0].get("target_stage", "palm-diagnosis-and-repair")],
            "modes": ["diagnosis"],
            "failure_type": diagnosis["diagnosis"].get("failure_type", "unknown"),
            "root_cause": diagnosis["diagnosis"].get("root_cause", ""),
            "repair_action": diagnosis["recommended_fixes"][0],
            "status": "candidate",
            "success_count": 0,
            "failure_count": 0,
            "confidence": diagnosis["diagnosis"].get("confidence", 0.0),
            "created_at": _now(),
            "updated_at": _now(),
        }
        StateManager.append_jsonl(record, project_id, "diagnosis", "palm", "issue_resolution_registry.jsonl")
