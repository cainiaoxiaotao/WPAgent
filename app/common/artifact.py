"""ArtifactManager — 产物注册与验证。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.common.state import StateManager
from app.common.models import Artifact


_ARTIFACT_REGISTRY = ("artifacts", "registry.json")


class ArtifactManager:
    """Artifact 注册、查询、验证。"""

    @classmethod
    def _registry_path(cls, project_id: str, case_id: str) -> tuple[str, ...]:
        return (project_id, "cases", case_id, *_ARTIFACT_REGISTRY)

    @classmethod
    def _load_registry(cls, project_id: str, case_id: str) -> dict[str, Any]:
        data = StateManager.load_json(*cls._registry_path(project_id, case_id))
        return data if isinstance(data, dict) else {"artifacts": []}

    @classmethod
    def _save_registry(cls, project_id: str, case_id: str, registry: dict[str, Any]) -> None:
        StateManager.save_json(registry, *cls._registry_path(project_id, case_id))

    @classmethod
    def register_artifact(
        cls, project_id: str, case_id: str, artifact: Artifact
    ) -> Artifact:
        """注册一个新 artifact。"""
        registry = cls._load_registry(project_id, case_id)
        # 去重：如果同一 artifact_id 已存在，覆盖
        existing = [a for a in registry["artifacts"] if a["artifact_id"] != artifact.artifact_id]
        existing.append(artifact.to_dict())
        registry["artifacts"] = existing
        cls._save_registry(project_id, case_id, registry)
        return artifact

    @classmethod
    def get_artifact(
        cls, project_id: str, case_id: str, artifact_id: str
    ) -> Artifact | None:
        """按 ID 获取 artifact。"""
        registry = cls._load_registry(project_id, case_id)
        for a in registry.get("artifacts", []):
            if a["artifact_id"] == artifact_id:
                return Artifact.from_dict(a)
        return None

    @classmethod
    def list_artifacts(
        cls, project_id: str, case_id: str, artifact_type: str | None = None
    ) -> list[Artifact]:
        """列出案例的所有 artifact，可按类型过滤。"""
        registry = cls._load_registry(project_id, case_id)
        result = []
        for a in registry.get("artifacts", []):
            if artifact_type and a.get("artifact_type") != artifact_type:
                continue
            result.append(Artifact.from_dict(a))
        return result

    @classmethod
    def verify_artifact(
        cls, project_id: str, case_id: str, artifact_id: str
    ) -> dict[str, Any]:
        """验证 artifact：检查文件存在性。"""
        artifact = cls.get_artifact(project_id, case_id, artifact_id)
        if artifact is None:
            return {"verified": False, "reason": "artifact_not_found"}

        # 限制 artifact 路径必须在 case 根目录下
        case_root = StateManager._resolve(project_id, "cases", case_id)
        art_path = Path(artifact.path).resolve()
        try:
            art_path.relative_to(case_root)
        except ValueError:
            return {"verified": False, "reason": "artifact_path_outside_case_root"}

        p = art_path
        exists = p.exists()
        is_file = p.is_file() if exists else False
        size = p.stat().st_size if is_file else 0

        return {
            "verified": exists and is_file,
            "artifact_id": artifact_id,
            "path": artifact.path,
            "exists": exists,
            "is_file": is_file,
            "size": size,
            "checksum_match": None,  # checksum 验证后续实现
        }
