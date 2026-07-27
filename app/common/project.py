"""ProjectManager — 项目管理。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any

from app.common.state import StateManager
from app.common.models import Project


_PROJECT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


class ProjectManager:
    """项目（工作空间）CRUD。"""

    @staticmethod
    def _validate_project_id(project_id: str) -> None:
        if not _PROJECT_ID_PATTERN.fullmatch(project_id):
            raise ValueError(
                "project_id 必须以字母或数字开头，只能包含字母、数字、"
                "下划线、短横线和点，长度不超过 128 个字符。"
            )

    @staticmethod
    def _project_dir(project_id: str) -> Path:
        return StateManager._resolve(project_id)

    @staticmethod
    def _project_path(project_id: str) -> tuple[str, ...]:
        return (project_id, "project.json")

    @classmethod
    def create_project(
        cls,
        project_id: str,
        metadata: dict[str, Any] | None = None,
        *,
        name: str | None = None,
        description: str = "",
        active_conversation_id: str | None = None,
    ) -> Project:
        """创建新项目。如果已存在，加载并返回已有项目。"""
        cls._validate_project_id(project_id)
        existing = cls.get_project(project_id)
        if existing:
            return existing

        project = Project(
            project_id=project_id,
            name=name or project_id,
            description=description,
            active_conversation_id=active_conversation_id,
            metadata=metadata or {},
        )
        StateManager.save_json(project.to_dict(), *cls._project_path(project_id))
        return project

    @classmethod
    def get_project(cls, project_id: str) -> Project | None:
        """按 ID 获取项目。"""
        cls._validate_project_id(project_id)
        data = StateManager.load_json(*cls._project_path(project_id))
        if data is None:
            return None
        return Project.from_dict(data)

    @classmethod
    def list_projects(cls) -> list[str]:
        """列出所有项目 ID。"""
        project_ids: list[str] = []
        for project_id in StateManager.list_subdirs():
            if StateManager.exists(project_id, "project.json"):
                project_ids.append(project_id)
        return project_ids

    @classmethod
    def get_project_root(cls, project_id: str) -> Path:
        """获取项目根目录。"""
        cls._validate_project_id(project_id)
        return cls._project_dir(project_id)

    @classmethod
    def update_project(
        cls, project_id: str, updates: dict[str, Any]
    ) -> Project | None:
        """更新项目元数据。"""
        project = cls.get_project(project_id)
        if project is None:
            return None
        for field_name in (
            "name",
            "description",
            "active_conversation_id",
        ):
            if field_name in updates:
                setattr(project, field_name, updates[field_name])
        if "metadata" in updates:
            project.metadata.update(updates["metadata"])
        project.updated_at = datetime.now().isoformat()
        StateManager.save_json(project.to_dict(), *cls._project_path(project_id))
        return project
