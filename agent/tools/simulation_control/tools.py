"""SimulationCase 和 WorkflowStep 控制工具。"""

from __future__ import annotations

import json
from typing import Any

from agno.tools import tool

from agent.output import info
from agent.records.software_run_records import list_software_runs
from agent.records.simulation_records import (
    activate_config_version,
    create_simulation_case,
    create_workflow_steps,
    get_config_version,
    get_simulation_case,
    get_workflow_step,
    list_simulation_cases,
    list_config_versions,
    list_workflow_steps,
    update_simulation_case_status,
    update_simulation_case_details,
    update_workflow_step_status,
    validate_workflow_step_definitions,
)
from app.common.lifecycle_ids import normalize_lifecycle_id
from app.functions.domain_geometry import normalize_domain_requirement
from app.common.artifact import ArtifactManager
from app.common.conversation import ConversationManager
from app.common.context import RuntimeContextManager
from app.common.simulation_case import SimulationCaseManager
from app.common.simulation_case import SIMULATION_CASE_LIFECYCLE_STATUSES
from app.common.workflow_step import WorkflowStepManager
from app.common.workflow_step import WORKFLOW_STEP_LIFECYCLE_STATUSES


_CASE_STATUSES = SIMULATION_CASE_LIFECYCLE_STATUSES
_WRF_REQUIRED_VALIDATION_LEVELS = ("L1", "L2")


# 将工具结果统一编码为可被 Runtime 解析的 JSON 字符串。
def _json_response(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)


# 将工具异常转换成稳定的错误结构，避免异常直接中断 LLM 工具循环。
def _error_response(exc: Exception) -> str:
    return _json_response({
        "status": "error",
        "error": str(exc),
        "error_type": exc.__class__.__name__,
    })


# 判断 WorkflowStep 是否表示 WRF 输出验证。
def _is_wrf_output_validation_step(step) -> bool:
    """兼容英文标题、中文标题和规划时写入的 stage 元数据。"""
    title = str(step.title or "").strip().lower().replace("_", "-")
    metadata_stage = str(
        (step.metadata or {}).get("stage") or ""
    ).strip().lower().replace("_", "-")
    skill_refs = {
        str(item).strip().lower().replace("_", "-")
        for item in (step.skill_refs or [])
    }
    return (
        title == "wrf-output-validation"
        or ("wrf" in title and "输出验证" in title)
        or "wrf-output-validation" in skill_refs
        or (
            metadata_stage in {"output-validation", "wrf-output-validation"}
            and "wrf" in title
        )
    )


# 返回 WRF 标准验证中尚未通过的等级。
def _missing_wrf_validation_levels(step) -> list[str]:
    """只有保存在 WorkflowStep 中且 passed=true 的证据才算通过。"""
    validation_levels = dict((step.metadata or {}).get("validation_levels") or {})
    return [
        level
        for level in _WRF_REQUIRED_VALIDATION_LEVELS
        if not bool((validation_levels.get(level) or {}).get("passed", False))
    ]


# 阻止绕过验证证据直接完成 WorkflowStep 或 SimulationCase。
def _enforce_wrf_validation_completion_gate(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    *,
    workflow_step_id: str = "",
    completing_simulation_case: bool = False,
) -> None:
    """WRF L1/L2 未齐全时拒绝 completed 状态。"""
    steps = list_workflow_steps(project_id, conversation_id, simulation_case_id)
    validation_steps = [
        step for step in steps if _is_wrf_output_validation_step(step)
    ]
    if workflow_step_id:
        validation_steps = [
            step
            for step in validation_steps
            if step.workflow_step_id == workflow_step_id
        ]
    for step in validation_steps:
        missing_levels = _missing_wrf_validation_levels(step)
        if missing_levels:
            target_name = (
                "SimulationCase"
                if completing_simulation_case
                else "WRF 输出验证 WorkflowStep"
            )
            raise ValueError(
                f"{target_name} 不能标记为 completed："
                f"缺少通过证据 {', '.join(missing_levels)}。"
            )


# 解析可选的 JSON 对象参数，例如 SimulationCase.metadata。
def _parse_json_object(raw: str, field_name: str) -> dict[str, Any]:
    if not raw.strip():
        return {}
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError(f"{field_name} 必须是 JSON 对象。")
    return value


# 统一 SimulationCase.metadata 中的 domain_requirement 结构，避免后续校验器读不到目标经纬度。
def _normalize_simulation_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    normalized_metadata = dict(metadata)
    requirement = normalized_metadata.get("domain_requirement")
    if requirement is None:
        return normalized_metadata
    if not isinstance(requirement, dict):
        return normalized_metadata

    extra_fields = {
        key: value
        for key, value in requirement.items()
        if key
        not in {
            "center",
            "lat",
            "lon",
            "lng",
            "latitude",
            "longitude",
            "mode",
            "target_domain",
            "tolerance_km",
            "min_edge_buffer_km",
        }
    }
    normalized_requirement = normalize_domain_requirement(requirement)
    if normalized_requirement is None:
        return normalized_metadata
    normalized_metadata["domain_requirement"] = {
        **normalized_requirement,
        **extra_fields,
    }
    return normalized_metadata


# 解析 WorkflowStep 数组，并提前拒绝格式错误的规划结果。
def _parse_step_definitions(raw: str) -> list[dict[str, Any]]:
    value = json.loads(raw)
    if not isinstance(value, list) or not value:
        raise ValueError("steps_json 必须是非空 JSON 数组。")
    return validate_workflow_step_definitions(value)


# 校验 Runtime 是否已经为工具注入 Project 和 Conversation 范围。
def _require_conversation_scope(project_id: str, conversation_id: str) -> None:
    if not normalize_lifecycle_id(project_id):
        raise ValueError("缺少 project_id，Runtime 未提供当前 Project。")
    if not normalize_lifecycle_id(conversation_id):
        raise ValueError("缺少 conversation_id，Runtime 未提供当前 Conversation。")


# 校验需要已有 SimulationCase 的工具调用范围。
def _require_simulation_scope(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
) -> None:
    _require_conversation_scope(project_id, conversation_id)
    if not normalize_lifecycle_id(simulation_case_id):
        raise ValueError("缺少 simulation_case_id，请先创建或选择 SimulationCase。")


# 从 WorkflowStep 中提取下一阶段应加载的主 Skill 名称。
def _recommended_skill_for_step(step: Any) -> str | None:
    """优先使用 skill_refs；标准阶段也允许直接使用 Skill 名称作为 title。"""
    if step is None:
        return None
    skill_refs = list(getattr(step, "skill_refs", []) or [])
    if skill_refs:
        return skill_refs[0]
    title = str(getattr(step, "title", "") or "").strip()
    return title or None


@tool(name="create_simulation_case", show_result=True)
def _handle_create_simulation_case(
    title: str,
    objective: str,
    metadata_json: str = "",
    lifecycle_status: str = "planning",
    simulation_case_id: str = "",
    project_id: str = "",
    conversation_id: str = "",
) -> str:
    """创建新的 SimulationCase，或显式更新指定的已有案例。

    Args:
        title: 面向用户的案例标题。
        objective: 数值模拟目标、范围和预期成果。
        metadata_json: 需求信息 JSON 对象，可包含 requirements、domain_requirement、hard_constraints、success_criteria、forbidden_downgrades、simulation_type、target_area、target_time、known_constraints 和 missing_required_info。
        lifecycle_status: 案例状态，规划阶段通常使用 planning 或 blocked。
        simulation_case_id: 可选自定义 ID；留空时必须创建新案例，Runtime 不会继承当前案例 ID。
        project_id: 当前 Project ID，由 Runtime 自动提供。
        conversation_id: 当前 Conversation ID，由 Runtime 自动提供。
    """
    # info("[tool calling]: create_simulation_case")
    try:
        project_id = normalize_lifecycle_id(project_id)
        conversation_id = normalize_lifecycle_id(conversation_id)
        simulation_case_id = normalize_lifecycle_id(simulation_case_id)
        _require_conversation_scope(project_id, conversation_id)
        if lifecycle_status not in _CASE_STATUSES:
            raise ValueError(f"不支持的 SimulationCase 状态: {lifecycle_status}")
        metadata = _normalize_simulation_metadata(
            _parse_json_object(metadata_json, "metadata_json")
        )
        existing = (
            get_simulation_case(project_id, conversation_id, simulation_case_id)
            if simulation_case_id
            else None
        )
        if existing is not None:
            simulation_case = update_simulation_case_details(
                project_id,
                conversation_id,
                simulation_case_id,
                title=title.strip(),
                objective=objective.strip(),
                lifecycle_status=lifecycle_status,
                metadata=metadata,
            )
            if simulation_case is None:
                raise ValueError(f"SimulationCase 更新失败: {simulation_case_id}")
            action = "updated"
        else:
            simulation_case = create_simulation_case(
                project_id,
                conversation_id,
                simulation_case_id=simulation_case_id or None,
                title=title.strip(),
                objective=objective.strip(),
                lifecycle_status=lifecycle_status,
                metadata=metadata,
            )
            action = "created"
        return _json_response({
            "status": "ok",
            "action": action,
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case.simulation_case_id,
            "simulation_case": simulation_case.to_dict(),
        })
    except Exception as exc:
        return _error_response(exc)


@tool(name="list_simulation_cases", show_result=True)
def _handle_list_simulation_cases(
    project_id: str = "",
    conversation_id: str = "",
) -> str:
    """列出当前 Conversation 下已有的 SimulationCase，供规划阶段判断是否复用。"""
    # info("[tool calling]: list_simulation_cases")
    try:
        project_id = normalize_lifecycle_id(project_id)
        conversation_id = normalize_lifecycle_id(conversation_id)
        _require_conversation_scope(project_id, conversation_id)
        cases = list_simulation_cases(project_id, conversation_id)
        return _json_response({
            "status": "ok",
            "project_id": project_id,
            "conversation_id": conversation_id,
            "count": len(cases),
            "simulation_cases": [item.to_dict() for item in cases],
        })
    except Exception as exc:
        return _error_response(exc)


@tool(name="get_simulation_case", show_result=True)
def _handle_get_simulation_case(
    simulation_case_id: str = "",
    project_id: str = "",
    conversation_id: str = "",
) -> str:
    """读取 SimulationCase 及其步骤、软件运行和近期产物摘要。"""
    # info("[tool calling]: get_simulation_case")
    try:
        project_id = normalize_lifecycle_id(project_id)
        conversation_id = normalize_lifecycle_id(conversation_id)
        simulation_case_id = normalize_lifecycle_id(simulation_case_id)
        _require_simulation_scope(project_id, conversation_id, simulation_case_id)
        simulation_case = get_simulation_case(
            project_id,
            conversation_id,
            simulation_case_id,
        )
        if simulation_case is None:
            raise ValueError(f"SimulationCase 不存在: {simulation_case_id}")
        workflow_steps = list_workflow_steps(
            project_id,
            conversation_id,
            simulation_case_id,
        )
        software_runs = list_software_runs(
            project_id,
            conversation_id,
            simulation_case_id,
        )
        artifacts = sorted(
            ArtifactManager.list_artifacts(
                project_id,
                conversation_id,
                simulation_case_id,
            ),
            key=lambda item: item.created_at,
            reverse=True,
        )
        return _json_response({
            "status": "ok",
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "simulation_case": simulation_case.to_dict(),
            "workflow_steps": [
                {
                    "workflow_step_id": step.workflow_step_id,
                    "order_index": step.order_index,
                    "title": step.title,
                    "lifecycle_status": step.lifecycle_status,
                    "status_reason": step.status_reason,
                    "output_artifact_ids": step.output_artifact_ids,
                }
                for step in workflow_steps
            ],
            "software_runs": [
                {
                    "software_run_id": run.software_run_id,
                    "workflow_step_id": run.workflow_step_id,
                    "software_name": run.software_name,
                    "lifecycle_status": run.lifecycle_status,
                    "stage": run.metadata.get("stage") or run.metadata.get("failure_stage"),
                    "remote_run_dir": run.metadata.get("remote_run_dir"),
                    "output_artifact_ids": run.output_artifact_ids,
                    "fdda_verification": run.metadata.get("fdda_verification"),
                    "collect_status": run.metadata.get("collect_status"),
                }
                for run in software_runs
            ],
            "artifact_count": len(artifacts),
            "recent_artifacts": [
                {
                    "artifact_id": artifact.artifact_id,
                    "artifact_type": artifact.artifact_type,
                    "lifecycle_status": artifact.lifecycle_status,
                    "workflow_step_id": artifact.workflow_step_id,
                    "locations": artifact.locations,
                    "source": artifact.source,
                }
                for artifact in artifacts[:20]
            ],
        })
    except Exception as exc:
        return _error_response(exc)


@tool(name="set_runtime_context", show_result=True)
def _handle_set_runtime_context(
    simulation_case_id: str,
    workflow_step_id: str = "",
    project_id: str = "",
    conversation_id: str = "",
) -> str:
    """显式切换 Runtime 当前工作的 SimulationCase 和 WorkflowStep。

    Args:
        simulation_case_id: 要切换到的目标 SimulationCase ID。
        workflow_step_id: 可选目标 WorkflowStep ID；留空时使用该案例的 active_workflow_step_id。
        project_id: 当前 Project ID，由 Runtime 自动提供。
        conversation_id: 当前 Conversation ID，由 Runtime 自动提供。
    """
    try:
        project_id = normalize_lifecycle_id(project_id)
        conversation_id = normalize_lifecycle_id(conversation_id)
        simulation_case_id = normalize_lifecycle_id(simulation_case_id)
        workflow_step_id = normalize_lifecycle_id(workflow_step_id)
        _require_simulation_scope(project_id, conversation_id, simulation_case_id)

        simulation_case = get_simulation_case(
            project_id,
            conversation_id,
            simulation_case_id,
        )
        if simulation_case is None:
            raise ValueError(f"SimulationCase 不存在: {simulation_case_id}")

        resolved_step_id = workflow_step_id or simulation_case.active_workflow_step_id
        workflow_step = None
        if resolved_step_id:
            workflow_step = get_workflow_step(
                project_id,
                conversation_id,
                simulation_case_id,
                resolved_step_id,
            )
            if workflow_step is None:
                raise ValueError(
                    "workflow_step_id 不属于目标 SimulationCase: "
                    f"{resolved_step_id}"
                )
            SimulationCaseManager.update_simulation_case(
                project_id,
                conversation_id,
                simulation_case_id,
                {"active_workflow_step_id": resolved_step_id},
            )

        ConversationManager.update_conversation(
            project_id,
            conversation_id,
            {"active_simulation_case_id": simulation_case_id},
        )
        existing_context = RuntimeContextManager.get_context(project_id, conversation_id)
        updates = {
            "simulation_case_id": simulation_case_id,
            "workflow_step_id": resolved_step_id,
        }
        if existing_context is None:
            RuntimeContextManager.create_context(
                project_id,
                conversation_id,
                simulation_case_id=simulation_case_id,
                workflow_step_id=resolved_step_id,
            )
        else:
            RuntimeContextManager.update_context(project_id, conversation_id, updates)

        return _json_response({
            "status": "ok",
            "action": "activated",
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "workflow_step_id": resolved_step_id,
            "active_simulation_case_id": simulation_case_id,
            "active_workflow_step_id": resolved_step_id,
            "recommended_next_skill": _recommended_skill_for_step(workflow_step),
            "simulation_case": (
                SimulationCaseManager.get_simulation_case(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                ).to_dict()
            ),
            "workflow_step": (
                workflow_step.to_dict() if workflow_step is not None else None
            ),
        })
    except Exception as exc:
        return _error_response(exc)


@tool(name="create_workflow_steps", show_result=True)
def _handle_create_workflow_steps(
    steps_json: str,
    sequential: bool = True,
    active_step_index: int = 0,
    simulation_case_id: str = "",
    project_id: str = "",
    conversation_id: str = "",
) -> str:
    """为当前 SimulationCase 批量创建有序 WorkflowStep。

    Args:
        steps_json: WorkflowStep JSON 数组。每项必须包含 title；可包含 description、skill_refs、lifecycle_status、status_reason、depends_on_step_ids、input_artifact_ids、output_artifact_ids 和 metadata。系统会生成步骤 ID 和顺序号，拒绝其他字段。
        sequential: 是否自动让后一个步骤依赖前一个步骤。
        active_step_index: 创建完成后设为活动步骤的数组下标，从 0 开始。
        simulation_case_id: 当前 SimulationCase ID，由 Runtime 在创建案例后自动提供。
        project_id: 当前 Project ID，由 Runtime 自动提供。
        conversation_id: 当前 Conversation ID，由 Runtime 自动提供。
    """
    # info("[tool calling]: create_workflow_steps")
    try:
        project_id = normalize_lifecycle_id(project_id)
        conversation_id = normalize_lifecycle_id(conversation_id)
        simulation_case_id = normalize_lifecycle_id(simulation_case_id)
        _require_simulation_scope(project_id, conversation_id, simulation_case_id)
        steps = create_workflow_steps(
            project_id,
            conversation_id,
            simulation_case_id,
            _parse_step_definitions(steps_json),
            sequential=sequential,
            active_step_index=active_step_index,
        )
        active_step = steps[active_step_index]
        recommended_next_skill = _recommended_skill_for_step(active_step)
        return _json_response({
            "status": "ok",
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "workflow_step_id": active_step.workflow_step_id,
            "active_workflow_step_id": active_step.workflow_step_id,
            "recommended_next_skill": recommended_next_skill,
            "recommended_next_action": (
                f"加载 {recommended_next_skill} 并推进当前 WorkflowStep。"
                if recommended_next_skill
                else None
            ),
            "workflow_steps": [item.to_dict() for item in steps],
        })
    except Exception as exc:
        return _error_response(exc)


@tool(name="list_workflow_steps", show_result=True)
def _handle_list_workflow_steps(
    simulation_case_id: str = "",
    project_id: str = "",
    conversation_id: str = "",
) -> str:
    """按执行顺序列出当前 SimulationCase 的 WorkflowStep。"""
    # info("[tool calling]: list_workflow_steps")
    try:
        project_id = normalize_lifecycle_id(project_id)
        conversation_id = normalize_lifecycle_id(conversation_id)
        simulation_case_id = normalize_lifecycle_id(simulation_case_id)
        _require_simulation_scope(project_id, conversation_id, simulation_case_id)
        steps = list_workflow_steps(project_id, conversation_id, simulation_case_id)
        return _json_response({
            "status": "ok",
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "count": len(steps),
            "workflow_steps": [item.to_dict() for item in steps],
        })
    except Exception as exc:
        return _error_response(exc)


@tool(name="update_workflow_step_status", show_result=True)
def _handle_update_workflow_step_status(
    lifecycle_status: str = "",
    status_reason: str = "",
    simulation_case_lifecycle_status: str = "",
    simulation_case_status_reason: str = "",
    workflow_step_id: str = "",
    simulation_case_id: str = "",
    project_id: str = "",
    conversation_id: str = "",
) -> str:
    """更新当前 WorkflowStep，并可在同一次调用中更新 SimulationCase 总状态。

    Args:
        lifecycle_status: 当前 WorkflowStep 的目标状态；只更新案例时可留空。
        status_reason: WorkflowStep 状态变化的具体业务原因。
        simulation_case_lifecycle_status: 可选案例总状态。仅在语义明确时填写 completed、failed 或 cancelled 等状态。
        simulation_case_status_reason: 更新案例总状态的原因，必须说明用户目标是否满足或为何不可恢复。
        workflow_step_id: 当前 WorkflowStep ID，由 Runtime 自动提供。
        simulation_case_id: 当前 SimulationCase ID，由 Runtime 自动提供。
        project_id: 当前 Project ID，由 Runtime 自动提供。
        conversation_id: 当前 Conversation ID，由 Runtime 自动提供。
    """
    # info("[tool calling]: update_workflow_step_status")
    try:
        project_id = normalize_lifecycle_id(project_id)
        conversation_id = normalize_lifecycle_id(conversation_id)
        simulation_case_id = normalize_lifecycle_id(simulation_case_id)
        workflow_step_id = normalize_lifecycle_id(workflow_step_id)
        _require_simulation_scope(project_id, conversation_id, simulation_case_id)
        if not lifecycle_status and not simulation_case_lifecycle_status:
            raise ValueError("至少提供一个 WorkflowStep 或 SimulationCase 目标状态。")

        step = None
        if lifecycle_status:
            if not workflow_step_id:
                raise ValueError("缺少 workflow_step_id，Runtime 中没有当前活动步骤。")
            if lifecycle_status not in WORKFLOW_STEP_LIFECYCLE_STATUSES:
                raise ValueError(f"不支持的 WorkflowStep 状态: {lifecycle_status}")
            if not isinstance(status_reason, str) or not status_reason.strip():
                raise ValueError("更新 WorkflowStep 状态时必须提供 status_reason。")
            if lifecycle_status == "completed":
                _enforce_wrf_validation_completion_gate(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    workflow_step_id=workflow_step_id,
                )
            step = update_workflow_step_status(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
                lifecycle_status,
                status_reason=status_reason,
            )
            if step is None:
                raise ValueError(f"WorkflowStep 不存在: {workflow_step_id}")

        if simulation_case_lifecycle_status:
            if simulation_case_lifecycle_status not in _CASE_STATUSES:
                raise ValueError(
                    "不支持的 SimulationCase 状态: "
                    f"{simulation_case_lifecycle_status}"
                )
            if not simulation_case_status_reason.strip():
                raise ValueError("更新 SimulationCase 状态时必须提供原因。")
            if simulation_case_lifecycle_status == "completed":
                _enforce_wrf_validation_completion_gate(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    completing_simulation_case=True,
                )
            update_simulation_case_status(
                project_id,
                conversation_id,
                simulation_case_id,
                simulation_case_lifecycle_status,
                status_reason=simulation_case_status_reason,
            )
        simulation_case = get_simulation_case(
            project_id,
            conversation_id,
            simulation_case_id,
        )
        active_workflow_step_id = (
            simulation_case.active_workflow_step_id
            if simulation_case is not None
            else workflow_step_id
        )
        next_step = None
        if (
            lifecycle_status == "completed"
            and active_workflow_step_id
            and active_workflow_step_id != workflow_step_id
        ):
            next_step = get_workflow_step(
                project_id,
                conversation_id,
                simulation_case_id,
                active_workflow_step_id,
            )
        recommended_next_skill = _recommended_skill_for_step(next_step)
        return _json_response({
            "status": "ok",
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "workflow_step_id": workflow_step_id,
            "active_workflow_step_id": active_workflow_step_id,
            "next_workflow_step_id": (
                active_workflow_step_id
                if step is not None
                and lifecycle_status == "completed"
                and active_workflow_step_id != workflow_step_id
                else None
            ),
            "recommended_next_skill": recommended_next_skill,
            "recommended_next_action": (
                f"加载 {recommended_next_skill} 并推进下一 WorkflowStep。"
                if recommended_next_skill
                else None
            ),
            "workflow_step": step.to_dict() if step is not None else None,
            "simulation_case": (
                simulation_case.to_dict() if simulation_case is not None else None
            ),
        })
    except Exception as exc:
        return _error_response(exc)


@tool(name="get_config_version", show_result=True)
def _handle_get_config_version(
    config_version_id: str,
    simulation_case_id: str = "",
    project_id: str = "",
    conversation_id: str = "",
) -> str:
    """读取一个 ConfigVersion，查看配置 Artifact、校验证据和当前状态。"""
    try:
        project_id = normalize_lifecycle_id(project_id)
        conversation_id = normalize_lifecycle_id(conversation_id)
        simulation_case_id = normalize_lifecycle_id(simulation_case_id)
        config_version_id = normalize_lifecycle_id(config_version_id)
        _require_simulation_scope(project_id, conversation_id, simulation_case_id)
        config_version = get_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
        )
        if config_version is None:
            raise ValueError(f"ConfigVersion 不存在: {config_version_id}")
        return _json_response({
            "status": "ok",
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "config_version": config_version.to_dict(),
        })
    except Exception as exc:
        return _error_response(exc)


@tool(name="list_config_versions", show_result=True)
def _handle_list_config_versions(
    simulation_case_id: str = "",
    project_id: str = "",
    conversation_id: str = "",
) -> str:
    """列出当前 SimulationCase 下的全部 ConfigVersion。"""
    try:
        project_id = normalize_lifecycle_id(project_id)
        conversation_id = normalize_lifecycle_id(conversation_id)
        simulation_case_id = normalize_lifecycle_id(simulation_case_id)
        _require_simulation_scope(project_id, conversation_id, simulation_case_id)
        config_versions = list_config_versions(
            project_id,
            conversation_id,
            simulation_case_id,
        )
        return _json_response({
            "status": "ok",
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "count": len(config_versions),
            "config_versions": [item.to_dict() for item in config_versions],
        })
    except Exception as exc:
        return _error_response(exc)


@tool(name="activate_config_version", show_result=True)
def _handle_activate_config_version(
    config_version_id: str,
    simulation_case_id: str = "",
    project_id: str = "",
    conversation_id: str = "",
) -> str:
    """显式激活一个已通过校验的 ConfigVersion。"""
    try:
        project_id = normalize_lifecycle_id(project_id)
        conversation_id = normalize_lifecycle_id(conversation_id)
        simulation_case_id = normalize_lifecycle_id(simulation_case_id)
        config_version_id = normalize_lifecycle_id(config_version_id)
        _require_simulation_scope(project_id, conversation_id, simulation_case_id)
        config_version = activate_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
        )
        if config_version is None:
            raise ValueError(f"ConfigVersion 不存在: {config_version_id}")
        return _json_response({
            "status": "ok",
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "config_version": config_version.to_dict(),
        })
    except Exception as exc:
        return _error_response(exc)


SIMULATION_CONTROL_TOOLS = [
    _handle_create_simulation_case,
    _handle_list_simulation_cases,
    _handle_get_simulation_case,
    _handle_set_runtime_context,
    _handle_create_workflow_steps,
    _handle_list_workflow_steps,
    _handle_update_workflow_step_status,
    _handle_get_config_version,
    _handle_list_config_versions,
    _handle_activate_config_version,
]
