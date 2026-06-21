"""ProjectManager — 项目管理。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from app.common.state import StateManager
from app.common.models import Project


class ProjectManager:
    """项目（工作空间）CRUD。"""

    @staticmethod
    def _project_dir(project_id: str) -> Path:
        return StateManager._resolve(project_id)

    @staticmethod
    def _state_path(project_id: str) -> tuple[str, ...]:
        return (project_id, "state.json")

    @classmethod
    def create_project(
        cls, project_id: str, metadata: dict[str, Any] | None = None
    ) -> Project:
        """创建新项目。如果已存在，加载并返回已有项目。"""
        existing = cls.get_project(project_id)
        if existing:
            return existing

        project = Project(
            project_id=project_id,
            metadata=metadata or {},
        )
        StateManager.save_json(project.to_dict(), *cls._state_path(project_id))
        return project

    @classmethod
    def get_project(cls, project_id: str) -> Project | None:
        """按 ID 获取项目。"""
        data = StateManager.load_json(*cls._state_path(project_id))
        if data is None:
            return None
        return Project.from_dict(data)

    @classmethod
    def list_projects(cls) -> list[str]:
        """列出所有项目 ID。"""
        return StateManager.list_subdirs()

    @classmethod
    def get_project_root(cls, project_id: str) -> Path:
        """获取项目根目录。"""
        return cls._project_dir(project_id)

    @classmethod
    def update_project(
        cls, project_id: str, updates: dict[str, Any]
    ) -> Project | None:
        """更新项目元数据。"""
        project = cls.get_project(project_id)
        if project is None:
            return None
        if "metadata" in updates:
            project.metadata.update(updates["metadata"])
        project.updated_at = datetime.now().isoformat()
        StateManager.save_json(project.to_dict(), *cls._state_path(project_id))
        return project
