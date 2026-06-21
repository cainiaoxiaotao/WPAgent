"""JobManager — 作业管理。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.common.state import StateManager
from app.common.models import Job


_JOB_REGISTRY = ("jobs", "registry.json")


class JobManager:
    """Job CRUD 及状态更新，支持本地 job_id 与 remote_job_id 分离。"""

    @classmethod
    def _registry_path(cls, project_id: str, case_id: str) -> tuple[str, ...]:
        return (project_id, "cases", case_id, *_JOB_REGISTRY)

    @classmethod
    def _load_registry(cls, project_id: str, case_id: str) -> dict[str, Any]:
        data = StateManager.load_json(*cls._registry_path(project_id, case_id))
        return data if isinstance(data, dict) else {"jobs": []}

    @classmethod
    def _save_registry(
        cls, project_id: str, case_id: str, registry: dict[str, Any]
    ) -> None:
        StateManager.save_json(registry, *cls._registry_path(project_id, case_id))

    @classmethod
    def create_job(
        cls, project_id: str, case_id: str, job: Job
    ) -> Job:
        """创建一个作业。"""
        registry = cls._load_registry(project_id, case_id)
        existing = [j for j in registry["jobs"] if j["job_id"] != job.job_id]
        existing.append(job.to_dict())
        registry["jobs"] = existing
        cls._save_registry(project_id, case_id, registry)
        return job

    @classmethod
    def get_job(
        cls, project_id: str, case_id: str, job_id: str
    ) -> Job | None:
        """按 ID 获取作业。"""
        registry = cls._load_registry(project_id, case_id)
        for j in registry.get("jobs", []):
            if j["job_id"] == job_id:
                return Job.from_dict(j)
        return None

    @classmethod
    def list_jobs(
        cls, project_id: str, case_id: str, status: str | None = None
    ) -> list[Job]:
        """列出案例的所有作业，可按状态过滤。"""
        registry = cls._load_registry(project_id, case_id)
        result = []
        for j in registry.get("jobs", []):
            if status and j.get("status") != status:
                continue
            result.append(Job.from_dict(j))
        return result

    @classmethod
    def update_job_status(
        cls,
        project_id: str,
        case_id: str,
        job_id: str,
        status: str,
        updates: dict[str, Any] | None = None,
    ) -> Job | None:
        """更新作业状态和附加信息。"""
        registry = cls._load_registry(project_id, case_id)
        now = datetime.now().isoformat()
        for j in registry["jobs"]:
            if j["job_id"] == job_id:
                j["status"] = status
                j["updated_at"] = now
                if updates:
                    for key, value in updates.items():
                        if key == "remote_ref" and value is not None:
                            j["remote_ref"] = value
                        elif key != "job_id":
                            j[key] = value
                cls._save_registry(project_id, case_id, registry)
                return Job.from_dict(j)
        return None
