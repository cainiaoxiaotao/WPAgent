"""RuntimeContextManager — project 级 active case / plan 上下文。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.common.state import StateManager


class RuntimeContextManager:
    """持久化当前 project 的 active case 和 active plan。

    该上下文是 project 级别的最小实现。后续如果引入 session_id，可以在
    runtime_context/{session_id}.json 下扩展，不影响当前接口。
    """

    @staticmethod
    def _context_path(project_id: str) -> tuple[str, ...]:
        return (project_id, "runtime_context.json")

    @classmethod
    def get_context(cls, project_id: str) -> dict[str, Any]:
        data = StateManager.load_json(*cls._context_path(project_id))
        if isinstance(data, dict):
            return data
        return {
            "project_id": project_id,
            "active_case_id": None,
            "active_plan_id": None,
            "updated_at": None,
        }

    @classmethod
    def set_active_case(
        cls,
        project_id: str,
        case_id: str,
        plan_id: str | None = None,
    ) -> dict[str, Any]:
        context = cls.get_context(project_id)
        context["project_id"] = project_id
        context["active_case_id"] = case_id
        if plan_id is not None:
            context["active_plan_id"] = plan_id
        context["updated_at"] = datetime.now().isoformat()
        StateManager.save_json(context, *cls._context_path(project_id))
        return context

    @classmethod
    def set_active_plan(
        cls,
        project_id: str,
        case_id: str,
        plan_id: str,
    ) -> dict[str, Any]:
        context = cls.set_active_case(project_id, case_id)
        context["active_plan_id"] = plan_id
        context["updated_at"] = datetime.now().isoformat()
        StateManager.save_json(context, *cls._context_path(project_id))
        return context

    @classmethod
    def clear_active_case(cls, project_id: str) -> dict[str, Any]:
        context = cls.get_context(project_id)
        context["active_case_id"] = None
        context["active_plan_id"] = None
        context["updated_at"] = datetime.now().isoformat()
        StateManager.save_json(context, *cls._context_path(project_id))
        return context
