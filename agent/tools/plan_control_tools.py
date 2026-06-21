"""高层计划控制工具。

替代旧 agent.planning 的全局 `_PLAN_STATE` 工具。计划持久化到
data/projects/{project_id}/cases/{case_id}/plans/{plan_id}.json。
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from typing import Any

from agno.tools import tool

from app.capabilities.simulation_planning import (
    build_plan_from_template,
    list_plan_templates,
)
from app.common.case import CaseManager
from app.common.context import RuntimeContextManager
from app.common.event_bus import EventBus
from app.common.models import Plan, StageState
from app.common.plan import PlanManager
from app.common.project import ProjectManager


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_VALID_STAGE_STATUSES = {"pending", "running", "in_progress", "completed", "failed", "skipped"}
_VALID_PLAN_STATUSES = {"active", "completed", "failed", "cancelled", "superseded"}


def _json_response(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _error(exc: Exception) -> str:
    return _json_response({
        "status": "error",
        "error": str(exc),
        "error_type": exc.__class__.__name__,
    })


def _validate_id(value: str, field_name: str) -> None:
    if not value or not _SAFE_ID.match(value):
        raise ValueError(
            f"{field_name} 只能包含字母、数字、下划线、连字符和点，且长度不超过 128"
        )


def _parse_json_array(raw: str, field_name: str) -> list[dict[str, Any]]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{field_name} 不是合法 JSON: {exc}") from exc
    if not isinstance(parsed, list):
        raise ValueError(f"{field_name} 必须是 JSON array")
    for item in parsed:
        if not isinstance(item, dict):
            raise ValueError(f"{field_name} 每一项都必须是 JSON object")
    return parsed


def _stages_from_json(raw: str) -> list[StageState]:
    stage_items = _parse_json_array(raw, "stages_json")
    stages: list[StageState] = []
    for item in stage_items:
        stage_name = item.get("stage") or item.get("name")
        skill = item.get("skill") or stage_name
        if not stage_name or not skill:
            raise ValueError("stages_json 每项必须包含 stage/name 和 skill")
        stages.append(StageState(
            stage=str(stage_name),
            skill=str(skill),
            status=item.get("status", "pending"),
            required_inputs=item.get("required_inputs", []),
            blocked_by=item.get("blocked_by", []),
            backend_chain=item.get("backend_chain"),
            backend_stages=item.get("backend_stages", []),
            note=item.get("note"),
        ))
    return stages


def _next_plan_id() -> str:
    return "plan_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]


def _plan_progress(plan: Plan) -> dict[str, int]:
    stages = plan.stages
    return {
        "total": len(stages),
        "pending": sum(1 for s in stages if s.status == "pending"),
        "running": sum(1 for s in stages if s.status in ("running", "in_progress")),
        "completed": sum(1 for s in stages if s.status == "completed"),
        "failed": sum(1 for s in stages if s.status == "failed"),
        "skipped": sum(1 for s in stages if s.status == "skipped"),
    }


def _summarize_plan(plan: Plan) -> dict[str, Any]:
    data = plan.to_dict()
    data["progress"] = _plan_progress(plan)
    return data


@tool(name="create_plan", show_result=True)
def _handle_create_plan(
    project_id: str,
    case_id: str,
    plan_id: str = "",
    template: str = "wrf",
    description: str = "",
    stages_json: str = "",
) -> str:
    """创建一个持久化 workflow plan。

    Args:
        project_id: 项目 ID。
        case_id: case ID。
        plan_id: 可选计划 ID，留空自动生成。
        template: 模板名，可选 wrf、palm、wrf_to_palm、data_preparation、wrf_diagnosis、palm_diagnosis、visualization。
        description: 计划说明，会写入 plan metadata。
        stages_json: 可选自定义 stage JSON array；提供后覆盖 template。
    """
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if plan_id:
            _validate_id(plan_id, "plan_id")
        else:
            plan_id = _next_plan_id()

        ProjectManager.create_project(project_id)
        CaseManager.create_case(project_id, case_id)

        stages = _stages_from_json(stages_json) if stages_json else build_plan_from_template(template)
        current_stage = next((s.stage for s in stages if s.status == "pending"), None)
        plan = Plan(
            plan_id=plan_id,
            case_id=case_id,
            project_id=project_id,
            status="active",
            current_stage=current_stage,
            stages=stages,
        )
        PlanManager.create_plan(project_id, case_id, plan)
        context = RuntimeContextManager.set_active_plan(project_id, case_id, plan_id)
        if description:
            CaseManager.update_case_state(
                project_id,
                case_id,
                {"metadata": {"active_plan_description": description}},
            )
        EventBus.emit(
            "plan.created",
            {
                "plan_id": plan_id,
                "template": template,
                "description": description,
                "stage_count": len(stages),
            },
            project_id=project_id,
            case_id=case_id,
        )
        return _json_response({
            "status": "ok",
            "plan": _summarize_plan(plan),
            "runtime_context": context,
            "available_templates": list_plan_templates(),
        })
    except Exception as exc:
        return _error(exc)


@tool(name="get_plan", show_result=True)
def _handle_get_plan(project_id: str, case_id: str, plan_id: str = "") -> str:
    """读取指定 plan；plan_id 留空时读取 active plan。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if plan_id:
            _validate_id(plan_id, "plan_id")
            plan = PlanManager.get_plan(project_id, case_id, plan_id)
        else:
            plan = PlanManager.get_active_plan(project_id, case_id)
        if plan is None:
            return _json_response({"status": "not_found", "plan": None})
        return _json_response({"status": "ok", "plan": _summarize_plan(plan)})
    except Exception as exc:
        return _error(exc)


@tool(name="list_plans", show_result=True)
def _handle_list_plans(project_id: str, case_id: str) -> str:
    """列出 case 下所有 plan ID。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        plan_ids = PlanManager.list_plans(project_id, case_id)
        return _json_response({
            "status": "ok",
            "project_id": project_id,
            "case_id": case_id,
            "plan_ids": plan_ids,
            "count": len(plan_ids),
        })
    except Exception as exc:
        return _error(exc)


@tool(name="get_active_plan", show_result=True)
def _handle_get_active_plan(project_id: str, case_id: str) -> str:
    """读取 case 当前 active plan。"""
    return _handle_get_plan.entrypoint(project_id=project_id, case_id=case_id, plan_id="")


@tool(name="update_plan_step", show_result=True)
def _handle_update_plan_step(
    project_id: str,
    case_id: str,
    plan_id: str,
    stage: str,
    status: str,
    note: str = "",
) -> str:
    """更新 plan 中某个 stage 的状态。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        _validate_id(plan_id, "plan_id")
        if status not in _VALID_STAGE_STATUSES:
            raise ValueError(f"非法 stage status: {status}")
        existing = PlanManager.get_plan(project_id, case_id, plan_id)
        if existing is None:
            return _json_response({"status": "not_found", "plan": None})
        if not any(item.stage == stage for item in existing.stages):
            return _json_response({
                "status": "error",
                "error": f"plan '{plan_id}' 中不存在 stage '{stage}'",
                "error_type": "StageNotFound",
            })
        plan = PlanManager.update_step_status(
            project_id,
            case_id,
            plan_id,
            stage,
            status,
            note=note or None,
        )
        if plan is None:
            return _json_response({"status": "not_found", "plan": None})
        EventBus.emit(
            "plan.step_updated",
            {"plan_id": plan_id, "stage": stage, "status": status, "note": note},
            project_id=project_id,
            case_id=case_id,
        )
        return _json_response({"status": "ok", "plan": _summarize_plan(plan)})
    except Exception as exc:
        return _error(exc)


@tool(name="update_plan_status", show_result=True)
def _handle_update_plan_status(
    project_id: str,
    case_id: str,
    plan_id: str,
    status: str,
) -> str:
    """更新 plan 整体状态。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        _validate_id(plan_id, "plan_id")
        if status not in _VALID_PLAN_STATUSES:
            raise ValueError(f"非法 plan status: {status}")
        plan = PlanManager.update_plan_status(project_id, case_id, plan_id, status)
        if plan is None:
            return _json_response({"status": "not_found", "plan": None})
        EventBus.emit(
            "plan.status_updated",
            {"plan_id": plan_id, "status": status},
            project_id=project_id,
            case_id=case_id,
        )
        return _json_response({"status": "ok", "plan": _summarize_plan(plan)})
    except Exception as exc:
        return _error(exc)


@tool(name="reflect_on_plan", show_result=True)
def _handle_reflect_on_plan(project_id: str, case_id: str, plan_id: str = "") -> str:
    """汇总 plan 执行情况，供经验记录阶段使用。"""
    try:
        _validate_id(project_id, "project_id")
        _validate_id(case_id, "case_id")
        if plan_id:
            _validate_id(plan_id, "plan_id")
            plan = PlanManager.get_plan(project_id, case_id, plan_id)
        else:
            plan = PlanManager.get_active_plan(project_id, case_id)
        if plan is None:
            return _json_response({"status": "not_found", "reflection": None})

        failed = [s for s in plan.stages if s.status == "failed"]
        noted = [s for s in plan.stages if s.note]
        reflection = {
            "plan_id": plan.plan_id,
            "case_id": case_id,
            "project_id": project_id,
            "plan_status": plan.status,
            "progress": _plan_progress(plan),
            "failed_stages": [s.to_dict() for s in failed],
            "key_observations": [s.to_dict() for s in noted],
            "advice": (
                "存在失败 stage，建议进入诊断修复并写入 issue-resolution 经验。"
                if failed else
                "未发现失败 stage，可按需写入成功经验。"
            ),
        }
        return _json_response({"status": "ok", "reflection": reflection})
    except Exception as exc:
        return _error(exc)


PLAN_CONTROL_TOOLS = [
    _handle_create_plan,
    _handle_get_plan,
    _handle_list_plans,
    _handle_get_active_plan,
    _handle_update_plan_step,
    _handle_update_plan_status,
    _handle_reflect_on_plan,
]
