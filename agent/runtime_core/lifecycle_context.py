"""Runtime lifecycle context helpers.

The runtime keeps only lightweight pointers to the current lifecycle objects.
The authoritative records stay in app.common managers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.common.context import RuntimeContextManager
from app.common.lifecycle_ids import (
    PLACEHOLDER_LIFECYCLE_IDS,
    is_placeholder_lifecycle_id,
    normalize_lifecycle_id,
)
from agent.runtime_core.wrf_namelist_handoff import build_wrf_namelist_handoff


RUNTIME_CONTEXT_MARKER = "[RuntimeContextSnapshot]"


@dataclass
class RuntimeLifecycleState:
    """Current lifecycle pointers used by one WPAgent instance."""

    project_id: str | None = None
    conversation_id: str | None = None
    simulation_case_id: str | None = None
    workflow_step_id: str | None = None


_NESTED_LIFECYCLE_KEYS = (
    "conversation",
    "simulation_case",
    "workflow_step",
    "software_run",
    "config_version",
    "artifact",
    "runtime_context",
    "agent_run",
    "download_run",
    "external_ref",
)


# 从对话级 RuntimeContext 文件读取当前生命周期指针。
def load_lifecycle_state(
    project_id: str,
    conversation_id: str,
) -> RuntimeLifecycleState:
    """Return lifecycle pointers loaded from one Conversation RuntimeContext."""
    state = RuntimeLifecycleState(
        project_id=project_id,
        conversation_id=conversation_id,
    )
    context = RuntimeContextManager.get_context(project_id, conversation_id)
    if context is None:
        return state
    state.simulation_case_id = normalize_lifecycle_id(context.simulation_case_id) or None
    state.workflow_step_id = normalize_lifecycle_id(context.workflow_step_id) or None
    return state


# 初始化 Runtime 本轮使用的生命周期上下文。
def initialize_lifecycle_state(
    project_id: str,
    conversation_id: str,
) -> RuntimeLifecycleState:
    """Create the current scoped lifecycle state for one runtime call."""
    if not project_id:
        return RuntimeLifecycleState(conversation_id=conversation_id or None)
    if not conversation_id:
        return RuntimeLifecycleState(project_id=project_id)
    try:
        return load_lifecycle_state(project_id, conversation_id)
    except Exception:
        return RuntimeLifecycleState(
            project_id=project_id,
            conversation_id=conversation_id,
        )


# 从工具输入或工具输出中递归识别生命周期 ID。
def remember_lifecycle_ids(
    state: RuntimeLifecycleState,
    data: dict[str, Any] | None,
) -> None:
    """Update state with lifecycle IDs found in a mapping."""
    if not isinstance(data, dict):
        return

    project_id = data.get("project_id")
    conversation_id = data.get("conversation_id")
    simulation_case_id = data.get("simulation_case_id")
    workflow_step_id = data.get("workflow_step_id")

    project_id = normalize_lifecycle_id(data.get("project_id"))
    conversation_id = normalize_lifecycle_id(data.get("conversation_id"))
    simulation_case_id = normalize_lifecycle_id(data.get("simulation_case_id"))
    workflow_step_id = normalize_lifecycle_id(data.get("workflow_step_id"))

    if project_id and not state.project_id:
        state.project_id = project_id
    if conversation_id and not state.conversation_id:
        state.conversation_id = conversation_id
    action = str(data.get("action") or "").strip().lower()
    explicit_case_activation = action in {
        "created",
        "activated",
        "context_set",
        "selected",
        "resumed",
    }
    if simulation_case_id and (
        not state.simulation_case_id
        or simulation_case_id == state.simulation_case_id
        or explicit_case_activation
    ):
        if (
            explicit_case_activation
            and simulation_case_id != state.simulation_case_id
        ):
            state.workflow_step_id = None
        state.simulation_case_id = simulation_case_id
    if workflow_step_id and (
        not simulation_case_id
        or simulation_case_id == state.simulation_case_id
    ):
        state.workflow_step_id = workflow_step_id

    active_simulation_case_id = normalize_lifecycle_id(
        data.get("active_simulation_case_id")
    )
    active_workflow_step_id = normalize_lifecycle_id(
        data.get("active_workflow_step_id")
    )

    for key in _NESTED_LIFECYCLE_KEYS:
        nested = data.get(key)
        if isinstance(nested, dict):
            remember_lifecycle_ids(state, nested)

    # 顶层 active 指针描述工具操作后的当前上下文，应覆盖嵌套对象中的旧步骤 ID。
    if active_simulation_case_id:
        state.simulation_case_id = active_simulation_case_id
    if active_workflow_step_id:
        state.workflow_step_id = active_workflow_step_id


# 校验 Runtime 当前指针是否仍指向真实生命周期对象。
def sanitize_lifecycle_state(
    state: RuntimeLifecycleState,
    *,
    previous_simulation_case_id: str | None = None,
    previous_workflow_step_id: str | None = None,
) -> list[str]:
    """Drop invented or stale lifecycle IDs before persisting runtime context."""
    warnings: list[str] = []
    if not state.project_id or not state.conversation_id:
        state.simulation_case_id = None
        state.workflow_step_id = None
        return warnings

    if not state.simulation_case_id:
        state.workflow_step_id = None
        return warnings

    try:
        from app.common.simulation_case import SimulationCaseManager
        from app.common.workflow_step import WorkflowStepManager

        simulation_case = SimulationCaseManager.get_simulation_case(
            state.project_id,
            state.conversation_id,
            state.simulation_case_id,
        )
        if simulation_case is None:
            warnings.append(f"simulation_case_id 不存在: {state.simulation_case_id}")
            state.simulation_case_id = previous_simulation_case_id
            state.workflow_step_id = previous_workflow_step_id
            return warnings

        if not state.workflow_step_id:
            return warnings

        workflow_step = WorkflowStepManager.get_workflow_step(
            state.project_id,
            state.conversation_id,
            state.simulation_case_id,
            state.workflow_step_id,
        )
        if workflow_step is None:
            warnings.append(f"workflow_step_id 不存在: {state.workflow_step_id}")
            if previous_simulation_case_id == state.simulation_case_id:
                state.workflow_step_id = previous_workflow_step_id
            else:
                state.workflow_step_id = None
    except Exception as exc:
        warnings.append(f"生命周期指针校验失败: {exc}")
        state.simulation_case_id = previous_simulation_case_id
        state.workflow_step_id = previous_workflow_step_id
    return warnings


# 把 Runtime 当前指针持久化到 RuntimeContext。
def persist_lifecycle_state(
    state: RuntimeLifecycleState,
    *,
    active_skill_names: list[str],
    active_tool_groups: list[str],
) -> None:
    """Create or update RuntimeContext for the current Conversation."""
    if not state.project_id or not state.conversation_id:
        return

    updates: dict[str, Any] = {
        "simulation_case_id": state.simulation_case_id,
        "workflow_step_id": state.workflow_step_id,
        "active_skill_names": active_skill_names,
        "active_tool_groups": active_tool_groups,
    }

    existing = RuntimeContextManager.get_context(
        state.project_id,
        state.conversation_id,
    )
    if existing is None:
        RuntimeContextManager.create_context(
            state.project_id,
            state.conversation_id,
            **updates,
        )
    else:
        RuntimeContextManager.update_context(
            state.project_id,
            state.conversation_id,
            updates,
        )


# 生成给下一轮 LLM 看的 RuntimeContext 简短提示。
def build_lifecycle_hint(state: RuntimeLifecycleState) -> str:
    """Return a compact lifecycle pointer hint for the next LLM round."""
    parts: list[str] = []
    if state.conversation_id:
        parts.append(f"conversation_id={state.conversation_id}")
    if state.simulation_case_id:
        parts.append(f"simulation_case_id={state.simulation_case_id}")
    if state.workflow_step_id:
        parts.append(f"workflow_step_id={state.workflow_step_id}")
    return " | ".join(parts)


# 构建给 LLM 看的当前生命周期快照，替代逐轮累积的短提示。
def build_runtime_context_snapshot(
    state: RuntimeLifecycleState,
    *,
    active_skill_names: list[str],
    active_tool_groups: list[str],
) -> dict[str, Any]:
    """Return a bounded, current-state snapshot for the next provider call."""
    snapshot: dict[str, Any] = lifecycle_state_to_dict(
        state,
        active_skill_names=active_skill_names,
        active_tool_groups=active_tool_groups,
    )
    if not (
        state.project_id
        and state.conversation_id
        and state.simulation_case_id
    ):
        return snapshot

    try:
        from app.common.simulation_case import SimulationCaseManager
        from app.common.software_run import SoftwareRunManager
        from app.common.workflow_step import WorkflowStepManager

        simulation_case = SimulationCaseManager.get_simulation_case(
            state.project_id,
            state.conversation_id,
            state.simulation_case_id,
        )
        if simulation_case is not None:
            snapshot["simulation_case"] = {
                "simulation_case_id": simulation_case.simulation_case_id,
                "title": simulation_case.title,
                "objective": simulation_case.objective,
                "lifecycle_status": simulation_case.lifecycle_status,
                "active_workflow_step_id": simulation_case.active_workflow_step_id,
                "metadata": _limited_mapping(simulation_case.metadata),
            }

        if state.workflow_step_id:
            workflow_step = WorkflowStepManager.get_workflow_step(
                state.project_id,
                state.conversation_id,
                state.simulation_case_id,
                state.workflow_step_id,
            )
            if workflow_step is not None:
                snapshot["workflow_step"] = {
                    "workflow_step_id": workflow_step.workflow_step_id,
                    "order_index": workflow_step.order_index,
                    "title": workflow_step.title,
                    "description": workflow_step.description,
                    "lifecycle_status": workflow_step.lifecycle_status,
                    "status_reason": workflow_step.status_reason,
                    "depends_on_step_ids": workflow_step.depends_on_step_ids,
                    "input_artifact_ids": workflow_step.input_artifact_ids,
                    "output_artifact_ids": workflow_step.output_artifact_ids,
                }

        run_ids = SoftwareRunManager.list_software_runs(
            state.project_id,
            state.conversation_id,
            state.simulation_case_id,
        )
        recent_runs = []
        for software_run_id in run_ids[-5:]:
            software_run = SoftwareRunManager.get_software_run(
                state.project_id,
                state.conversation_id,
                state.simulation_case_id,
                software_run_id,
            )
            if software_run is None:
                continue
            recent_runs.append({
                "software_run_id": software_run.software_run_id,
                "software_name": software_run.software_name,
                "workflow_step_id": software_run.workflow_step_id,
                "lifecycle_status": software_run.lifecycle_status,
                "config_version_ids": software_run.config_version_ids,
                "input_artifact_ids": software_run.input_artifact_ids,
                "output_artifact_ids": software_run.output_artifact_ids,
                "metadata": _limited_mapping(software_run.metadata),
            })
        snapshot["recent_software_runs"] = recent_runs
        wrf_namelist_handoff = build_wrf_namelist_handoff(state)
        if wrf_namelist_handoff:
            snapshot["config_generation_guard"] = wrf_namelist_handoff
    except Exception as exc:
        snapshot["snapshot_error"] = str(exc)
    return snapshot


# 压缩快照中的自由 metadata，避免把大日志塞进上下文。
def _limited_mapping(value: dict[str, Any] | None, limit: int = 20) -> dict[str, Any]:
    """Return a shallow bounded mapping with long strings shortened."""
    result: dict[str, Any] = {}
    for key, item in list((value or {}).items())[:limit]:
        if isinstance(item, str) and len(item) > 500:
            result[key] = item[:250] + "\n...[omitted]...\n" + item[-250:]
        elif isinstance(item, dict):
            result[key] = dict(list(item.items())[:10])
        elif isinstance(item, list):
            result[key] = item[:20]
        else:
            result[key] = item
    return result


# 将当前生命周期状态转换成摘要器可用的 dict。
def lifecycle_state_to_dict(
    state: RuntimeLifecycleState,
    *,
    active_skill_names: list[str],
    active_tool_groups: list[str],
) -> dict[str, Any]:
    """Return lifecycle context data for context summary injection."""
    return {
        "project_id": state.project_id,
        "conversation_id": state.conversation_id,
        "simulation_case_id": state.simulation_case_id,
        "workflow_step_id": state.workflow_step_id,
        "active_skill_names": active_skill_names,
        "active_tool_groups": active_tool_groups,
    }
