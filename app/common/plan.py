"""PlanManager — 阶段计划管理。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.common.state import StateManager
from app.common.models import Plan, StageState, PlanStep


class PlanManager:
    """Plan CRUD 及步骤状态更新。"""

    @staticmethod
    def _plan_path(project_id: str, case_id: str, plan_id: str) -> tuple[str, ...]:
        return (project_id, "cases", case_id, "plans", f"{plan_id}.json")

    @classmethod
    def create_plan(
        cls, project_id: str, case_id: str, plan: Plan
    ) -> Plan:
        """创建一个计划。"""
        StateManager.save_json(
            plan.to_dict(),
            *cls._plan_path(project_id, case_id, plan.plan_id),
        )
        return plan

    @classmethod
    def get_plan(
        cls, project_id: str, case_id: str, plan_id: str
    ) -> Plan | None:
        """按 ID 获取计划。"""
        data = StateManager.load_json(
            *cls._plan_path(project_id, case_id, plan_id)
        )
        if data is None:
            return None
        return Plan.from_dict(data)

    @classmethod
    def list_plans(cls, project_id: str, case_id: str) -> list[str]:
        """列出案例的所有计划 ID（文件名去.json 后缀）。"""
        dir_parts = (project_id, "cases", case_id, "plans")
        path = StateManager._resolve(*dir_parts)
        if not path.exists():
            return []
        return sorted(
            f.stem for f in path.iterdir() if f.suffix == ".json"
        )

    @classmethod
    def update_step_status(
        cls,
        project_id: str,
        case_id: str,
        plan_id: str,
        step_id: str,
        status: str,
        note: str | None = None,
    ) -> Plan | None:
        """更新计划中某个步骤的状态。"""
        plan = cls.get_plan(project_id, case_id, plan_id)
        if plan is None:
            return None

        now = datetime.now().isoformat()
        for stage in plan.stages:
            if stage.stage == step_id:
                stage.status = status
                if note:
                    stage.note = note
                if status in ("running", "in_progress") and stage.started_at is None:
                    stage.started_at = now
                if status in ("running", "in_progress"):
                    plan.current_stage = stage.stage
                if status in ("completed", "failed", "skipped"):
                    stage.completed_at = now
                    if plan.current_stage == stage.stage:
                        plan.current_stage = next(
                            (
                                s.stage for s in plan.stages
                                if s.status == "pending"
                            ),
                            None,
                        )
                stage.updated_at = now
                break

        plan.updated_at = now
        StateManager.save_json(
            plan.to_dict(),
            *cls._plan_path(project_id, case_id, plan_id),
        )
        return plan

    @classmethod
    def get_active_plan(
        cls, project_id: str, case_id: str
    ) -> Plan | None:
        """获取案例中状态为 'active' 的计划。"""
        plans = cls.list_plans(project_id, case_id)
        for pid in plans:
            plan = cls.get_plan(project_id, case_id, pid)
            if plan and plan.status == "active":
                return plan
        return None

    @classmethod
    def update_plan_status(
        cls,
        project_id: str,
        case_id: str,
        plan_id: str,
        status: str,
    ) -> Plan | None:
        """更新计划整体状态。"""
        plan = cls.get_plan(project_id, case_id, plan_id)
        if plan is None:
            return None
        plan.status = status
        plan.updated_at = datetime.now().isoformat()
        StateManager.save_json(
            plan.to_dict(),
            *cls._plan_path(project_id, case_id, plan_id),
        )
        return plan
