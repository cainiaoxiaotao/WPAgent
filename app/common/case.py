"""CaseManager — 案例管理。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from app.common.state import StateManager
from app.common.models import Case


_CASE_SUBDIRS = [
    "artifacts",
    "plans",
    "jobs",
    "logs",
    "wrf",
    "palm",
    "validation",
    "diagnosis",
    "reports",
]


class CaseManager:
    """Case CRUD，包括目录结构和状态管理。"""

    @staticmethod
    def _case_dir(project_id: str, case_id: str) -> Path:
        return StateManager._resolve(project_id, "cases", case_id)

    @staticmethod
    def _state_path(project_id: str, case_id: str) -> tuple[str, ...]:
        return (project_id, "cases", case_id, "state.json")

    @classmethod
    def create_case(
        cls,
        project_id: str,
        case_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> Case:
        """创建案例及其目录结构。"""
        existing = cls.get_case(project_id, case_id)
        if existing:
            return existing

        case = Case(
            case_id=case_id,
            project_id=project_id,
            metadata=metadata or {},
        )
        StateManager.save_json(case.to_dict(), *cls._state_path(project_id, case_id))

        # 创建子目录
        for sub in _CASE_SUBDIRS:
            StateManager.ensure_dir(project_id, "cases", case_id, sub)

        return case

    @classmethod
    def get_case(cls, project_id: str, case_id: str) -> Case | None:
        """按 ID 获取案例。"""
        data = StateManager.load_json(*cls._state_path(project_id, case_id))
        if data is None:
            return None
        return Case.from_dict(data)

    @classmethod
    def list_cases(cls, project_id: str) -> list[str]:
        """列出项目中所有案例 ID。"""
        return StateManager.list_subdirs(project_id, "cases")

    @classmethod
    def update_case_state(
        cls,
        project_id: str,
        case_id: str,
        updates: dict[str, Any],
    ) -> Case | None:
        """更新案例状态字段。"""
        case = cls.get_case(project_id, case_id)
        if case is None:
            return None
        for key, value in updates.items():
            if key == "metadata":
                case.metadata.update(value)
            elif hasattr(case, key):
                setattr(case, key, value)
        case.updated_at = datetime.now().isoformat()
        StateManager.save_json(case.to_dict(), *cls._state_path(project_id, case_id))
        return case

    @classmethod
    def get_case_root(cls, project_id: str, case_id: str) -> Path:
        """获取案例根目录。"""
        return cls._case_dir(project_id, case_id)

    @classmethod
    def case_dir_exists(cls, project_id: str, case_id: str) -> bool:
        return StateManager.exists(project_id, "cases", case_id)
