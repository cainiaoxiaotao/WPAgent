"""Simulation lifecycle records used by runtime and tools.

This module wraps the common lifecycle managers into practical operations such
as creating a simulation case, adding a workflow step, registering an artifact,
and changing run status.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from secrets import token_hex
from typing import Any

from app.common.artifact import ArtifactManager
from app.common.config_version import ConfigVersionManager
from app.common.models import (
    Artifact,
    ConfigVersion,
    SimulationCase,
    SoftwareRun,
    WorkflowStep,
)
from app.common.simulation_case import SimulationCaseManager
from app.common.software_run import SoftwareRunManager
from app.common.workflow_step import (
    WORKFLOW_STEP_LIFECYCLE_STATUSES,
    WorkflowStepManager,
)
from app.common.lifecycle_ids import normalize_lifecycle_id


CASE_TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
CASE_READY_FROM_STATUSES = {"planning"}
CASE_RUNNING_FROM_STATUSES = {"planning", "ready", "blocked", "running"}
CASE_BLOCKED_FROM_STATUSES = {"planning", "ready", "running", "blocked"}
WORKFLOW_STEP_INPUT_FIELDS = frozenset({
    "title",
    "description",
    "skill_refs",
    "lifecycle_status",
    "status_reason",
    "depends_on_step_ids",
    "input_artifact_ids",
    "output_artifact_ids",
    "metadata",
})


# 生成当前时间字符串，写入 started_at 或 completed_at。
def _now() -> str:
    return datetime.now().isoformat()


# 生成精确到秒的时间字符串，用于统一生成带时间的 ID。
def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


# 生成一个短随机串，让同一天内创建的 ID 不容易重复。
def _short_random() -> str:
    return token_hex(3)


# 按统一规则生成 ID，格式为 {prefix}_{yyyymmdd_HHMMSS}_{short_random}。
def _new_id(prefix: str) -> str:
    return f"{prefix}_{_timestamp()}_{_short_random()}"


# 校验并标准化传入 create_workflow_steps 的业务字段，拒绝系统管理字段。
def validate_workflow_step_definitions(
    step_definitions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not isinstance(step_definitions, list) or not step_definitions:
        raise ValueError("step_definitions 必须是非空数组。")

    normalized_definitions: list[dict[str, Any]] = []
    for index, item in enumerate(step_definitions):
        position = index + 1
        if not isinstance(item, dict):
            raise ValueError(f"第 {position} 个 WorkflowStep 必须是对象。")

        unexpected_fields = sorted(set(item) - WORKFLOW_STEP_INPUT_FIELDS)
        if unexpected_fields:
            fields = "、".join(unexpected_fields)
            raise ValueError(f"第 {position} 个 WorkflowStep 包含不允许的字段: {fields}")

        title = item.get("title")
        if not isinstance(title, str) or not title.strip():
            raise ValueError(f"第 {position} 个 WorkflowStep 缺少非空 title。")

        normalized: dict[str, Any] = {"title": title.strip()}
        for field_name in ("description", "status_reason"):
            if field_name in item:
                value = item[field_name]
                if not isinstance(value, str):
                    raise ValueError(f"第 {position} 个 WorkflowStep 的 {field_name} 必须是字符串。")
                normalized[field_name] = value

        if "lifecycle_status" in item:
            lifecycle_status = item["lifecycle_status"]
            if (
                not isinstance(lifecycle_status, str)
                or lifecycle_status not in WORKFLOW_STEP_LIFECYCLE_STATUSES
            ):
                raise ValueError(
                    f"第 {position} 个 WorkflowStep 的 lifecycle_status 不受支持: "
                    f"{lifecycle_status}"
                )
            normalized["lifecycle_status"] = lifecycle_status

        for field_name in (
            "skill_refs",
            "depends_on_step_ids",
            "input_artifact_ids",
            "output_artifact_ids",
        ):
            if field_name not in item:
                continue
            value = item[field_name]
            if not isinstance(value, list) or any(
                not isinstance(entry, str) or not entry.strip() for entry in value
            ):
                raise ValueError(
                    f"第 {position} 个 WorkflowStep 的 {field_name} "
                    "必须是非空字符串组成的数组。"
                )
            normalized[field_name] = list(value)

        if "metadata" in item:
            metadata = item["metadata"]
            if not isinstance(metadata, dict):
                raise ValueError(f"第 {position} 个 WorkflowStep 的 metadata 必须是对象。")
            normalized["metadata"] = dict(metadata)

        normalized_definitions.append(normalized)

    return normalized_definitions


# 按保守规则同步 SimulationCase 总状态，避免 LLM 直接自由修改案例状态。
def _sync_simulation_case_status(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    target_status: str,
    allowed_current_statuses: set[str],
    *,
    status_reason: str = "",
) -> SimulationCase | None:
    simulation_case = SimulationCaseManager.get_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
    )
    if simulation_case is None:
        return None
    if simulation_case.lifecycle_status in CASE_TERMINAL_STATUSES:
        return simulation_case
    if simulation_case.lifecycle_status not in allowed_current_statuses:
        return simulation_case
    updates: dict[str, Any] = {"lifecycle_status": target_status}
    if status_reason:
        metadata = dict(simulation_case.metadata or {})
        metadata["status_reason"] = status_reason
        updates["metadata"] = metadata
    if simulation_case.lifecycle_status == target_status:
        if "metadata" not in updates:
            return simulation_case
        return SimulationCaseManager.update_simulation_case(
            project_id,
            conversation_id,
            simulation_case_id,
            updates,
        )
    return SimulationCaseManager.update_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
        updates,
    )


# 生成一个 SimulationCase ID。
def new_simulation_case_id() -> str:
    return _new_id("sim")


# 生成一个 WorkflowStep ID。
def new_workflow_step_id() -> str:
    return _new_id("step")


# 生成一个 SoftwareRun ID。
def new_software_run_id() -> str:
    return _new_id("swrun")


# 生成一个 ConfigVersion ID。
def new_config_version_id() -> str:
    return _new_id("cfg")


# 生成一个 Artifact ID。
def new_artifact_id() -> str:
    return _new_id("art")


# 计算下一个工作流步骤的顺序号，避免调用方手动维护 order_index。
def next_workflow_order(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
) -> int:
    steps = WorkflowStepManager.list_workflow_steps(
        project_id,
        conversation_id,
        simulation_case_id,
    )
    if not steps:
        return 1
    return max(step.order_index for step in steps) + 1


# 创建一个数值模拟案例，并默认把它设为当前对话的活动案例。
def create_simulation_case(
    project_id: str,
    conversation_id: str,
    *,
    simulation_case_id: str | None = None,
    title: str | None = None,
    objective: str = "",
    lifecycle_status: str = "planning",
    metadata: dict[str, Any] | None = None,
    make_active: bool = True,
) -> SimulationCase:
    simulation_case_id = normalize_lifecycle_id(simulation_case_id)
    return SimulationCaseManager.create_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id or new_simulation_case_id(),
        title=title,
        objective=objective,
        lifecycle_status=lifecycle_status,
        metadata=metadata,
        make_active=make_active,
    )


# 更新已有数值模拟案例的可变业务信息，保留其 ID 和历史记录。
def update_simulation_case_details(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    *,
    title: str,
    objective: str,
    lifecycle_status: str,
    metadata: dict[str, Any],
) -> SimulationCase | None:
    """更新规划阶段修正后的案例需求与元数据。"""
    return SimulationCaseManager.update_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
        {
            "title": title,
            "objective": objective,
            "lifecycle_status": lifecycle_status,
            "metadata": metadata,
        },
    )


# 读取一个数值模拟案例。
def get_simulation_case(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
) -> SimulationCase | None:
    return SimulationCaseManager.get_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
    )


# 列出一个 Conversation 下的全部数值模拟案例，并返回完整记录。
def list_simulation_cases(
    project_id: str,
    conversation_id: str,
) -> list[SimulationCase]:
    simulation_cases: list[SimulationCase] = []
    for simulation_case_id in SimulationCaseManager.list_simulation_cases(
        project_id,
        conversation_id,
    ):
        simulation_case = SimulationCaseManager.get_simulation_case(
            project_id,
            conversation_id,
            simulation_case_id,
        )
        if simulation_case is not None:
            simulation_cases.append(simulation_case)
    return simulation_cases


# 更新数值模拟案例的状态，例如 planning、running、completed 或 failed。
def update_simulation_case_status(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    lifecycle_status: str,
    *,
    status_reason: str = "",
) -> SimulationCase | None:
    updates: dict[str, Any] = {"lifecycle_status": lifecycle_status}
    if lifecycle_status in {"completed", "failed", "cancelled"}:
        updates["active_workflow_step_id"] = None
    if status_reason:
        updates["metadata"] = {
            "lifecycle_status_reason": status_reason,
            "lifecycle_status_updated_at": _now(),
        }
    return SimulationCaseManager.update_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
        updates,
    )


# 创建一个工作流步骤；如果没有传 order_index，会自动接在最后。
def create_workflow_step(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    *,
    workflow_step_id: str | None = None,
    order_index: int | None = None,
    title: str | None = None,
    description: str = "",
    skill_refs: list[str] | None = None,
    lifecycle_status: str = "pending",
    status_reason: str = "",
    depends_on_step_ids: list[str] | None = None,
    input_artifact_ids: list[str] | None = None,
    output_artifact_ids: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
    make_active: bool = True,
) -> WorkflowStep:
    resolved_order_index = order_index
    if resolved_order_index is None:
        resolved_order_index = next_workflow_order(
            project_id,
            conversation_id,
            simulation_case_id,
        )

    return WorkflowStepManager.create_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id or new_workflow_step_id(),
        resolved_order_index,
        title=title,
        description=description,
        skill_refs=skill_refs,
        lifecycle_status=lifecycle_status,
        status_reason=status_reason,
        depends_on_step_ids=depends_on_step_ids,
        input_artifact_ids=input_artifact_ids,
        output_artifact_ids=output_artifact_ids,
        metadata=metadata,
        make_active=make_active,
    )


# 一次创建一组有序 WorkflowStep，并把指定步骤设为当前活动步骤。
def create_workflow_steps(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    step_definitions: list[dict[str, Any]],
    *,
    sequential: bool = True,
    active_step_index: int = 0,
) -> list[WorkflowStep]:
    step_definitions = validate_workflow_step_definitions(step_definitions)
    if active_step_index < 0 or active_step_index >= len(step_definitions):
        raise ValueError("active_step_index 超出 WorkflowStep 列表范围。")

    start_order = next_workflow_order(
        project_id,
        conversation_id,
        simulation_case_id,
    )
    step_ids = [new_workflow_step_id() for _ in step_definitions]

    created_steps: list[WorkflowStep] = []
    for index, item in enumerate(step_definitions):
        title = item["title"]

        explicit_dependencies = item.get("depends_on_step_ids")
        if explicit_dependencies is None and sequential and index > 0:
            depends_on_step_ids = [step_ids[index - 1]]
        else:
            depends_on_step_ids = explicit_dependencies or []

        step = create_workflow_step(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id=step_ids[index],
            order_index=start_order + index,
            title=title,
            description=item.get("description", ""),
            skill_refs=item.get("skill_refs", []),
            lifecycle_status=item.get("lifecycle_status", "pending"),
            status_reason=item.get("status_reason", ""),
            depends_on_step_ids=list(depends_on_step_ids),
            input_artifact_ids=item.get("input_artifact_ids", []),
            output_artifact_ids=item.get("output_artifact_ids", []),
            metadata=item.get("metadata", {}),
            make_active=False,
        )
        created_steps.append(step)

    SimulationCaseManager.update_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
        {"active_workflow_step_id": created_steps[active_step_index].workflow_step_id},
    )
    _sync_simulation_case_status(
        project_id,
        conversation_id,
        simulation_case_id,
        "ready",
        CASE_READY_FROM_STATUSES,
    )
    return created_steps


# 读取一个 WorkflowStep，供工具层查询当前步骤详情。
def get_workflow_step(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
) -> WorkflowStep | None:
    return WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
    )


# 按顺序列出一个 SimulationCase 下的全部 WorkflowStep。
def list_workflow_steps(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
) -> list[WorkflowStep]:
    return WorkflowStepManager.list_workflow_steps(
        project_id,
        conversation_id,
        simulation_case_id,
    )


# 找到当前步骤之后第一个依赖已满足且仍待执行的 WorkflowStep。
def next_executable_workflow_step(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    completed_workflow_step_id: str,
) -> WorkflowStep | None:
    steps = list_workflow_steps(project_id, conversation_id, simulation_case_id)
    statuses = {step.workflow_step_id: step.lifecycle_status for step in steps}
    current_order_index: int | None = None
    for step in steps:
        if step.workflow_step_id == completed_workflow_step_id:
            current_order_index = step.order_index
            break
    if current_order_index is None:
        return None

    for step in steps:
        if step.order_index <= current_order_index or step.lifecycle_status != "pending":
            continue
        if all(
            statuses.get(dependency_id) in {"completed", "skipped"}
            for dependency_id in step.depends_on_step_ids
        ):
            return step
    return None


# 把 SimulationCase 的活动步骤指向下一个可执行步骤；没有时保留当前完成步骤。
def advance_active_workflow_step(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    completed_workflow_step_id: str,
) -> WorkflowStep | None:
    next_step = next_executable_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        completed_workflow_step_id,
    )
    if next_step is None:
        return None
    simulation_case = SimulationCaseManager.get_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
    )
    metadata = dict(simulation_case.metadata or {}) if simulation_case else {}
    next_reason = (
        f"WorkflowStep {completed_workflow_step_id} 已完成，"
        f"下一步骤为 {next_step.title}。"
    )
    metadata.update({
        "status_reason": next_reason,
        "lifecycle_status_reason": next_reason,
        "lifecycle_status_updated_at": _now(),
    })
    SimulationCaseManager.update_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
        {
            "active_workflow_step_id": next_step.workflow_step_id,
            "metadata": metadata,
        },
    )
    return next_step


# 更新 WorkflowStep 状态和原因，统一处理开始、完成和失败时间。
def update_workflow_step_status(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    lifecycle_status: str,
    *,
    status_reason: str = "",
) -> WorkflowStep | None:
    updates: dict[str, Any] = {
        "lifecycle_status": lifecycle_status,
        "status_reason": status_reason,
    }
    if lifecycle_status == "running":
        updates["started_at"] = _now()
        updates["completed_at"] = None
    elif lifecycle_status in {"completed", "failed", "skipped"}:
        updates["completed_at"] = _now()

    step = WorkflowStepManager.update_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        updates,
    )
    if step is not None:
        if lifecycle_status == "running":
            _sync_simulation_case_status(
                project_id,
                conversation_id,
                simulation_case_id,
                "running",
                CASE_RUNNING_FROM_STATUSES,
                status_reason=status_reason,
            )
        elif lifecycle_status in {"blocked", "failed"}:
            _sync_simulation_case_status(
                project_id,
                conversation_id,
                simulation_case_id,
                "blocked",
                CASE_BLOCKED_FROM_STATUSES,
                status_reason=status_reason,
            )
        elif lifecycle_status in {"completed", "skipped"}:
            advance_active_workflow_step(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
            )
    return step


# 将工作流步骤标记为正在执行，并记录开始时间。
def start_workflow_step(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
) -> WorkflowStep | None:
    step = WorkflowStepManager.update_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        {
            "lifecycle_status": "running",
            "started_at": _now(),
        },
    )
    if step is not None:
        _sync_simulation_case_status(
            project_id,
            conversation_id,
            simulation_case_id,
            "running",
            CASE_RUNNING_FROM_STATUSES,
        )
    return step


# 将工作流步骤标记为完成，并记录完成时间。
def complete_workflow_step(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    *,
    status_reason: str = "",
) -> WorkflowStep | None:
    return update_workflow_step_status(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "completed",
        status_reason=status_reason,
    )


# 将工作流步骤标记为失败，并记录失败原因和完成时间。
def fail_workflow_step(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    status_reason: str,
) -> WorkflowStep | None:
    step = WorkflowStepManager.update_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        {
            "lifecycle_status": "failed",
            "status_reason": status_reason,
            "completed_at": _now(),
        },
    )
    if step is not None:
        _sync_simulation_case_status(
            project_id,
            conversation_id,
            simulation_case_id,
            "blocked",
            CASE_BLOCKED_FROM_STATUSES,
            status_reason=status_reason,
        )
    return step


# 创建一次软件运行记录，例如一次 WRF、PALM 或 WRF4PALM 运行。
def create_software_run(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    software_name: str,
    *,
    software_run_id: str | None = None,
    description: str = "",
    lifecycle_status: str = "pending",
    config_version_ids: list[str] | None = None,
    input_artifact_ids: list[str] | None = None,
    output_artifact_ids: list[str] | None = None,
    log_artifact_ids: list[str] | None = None,
    external_ref_ids: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> SoftwareRun:
    return SoftwareRunManager.create_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        software_run_id or new_software_run_id(),
        software_name,
        description=description,
        lifecycle_status=lifecycle_status,
        config_version_ids=config_version_ids,
        input_artifact_ids=input_artifact_ids,
        output_artifact_ids=output_artifact_ids,
        log_artifact_ids=log_artifact_ids,
        external_ref_ids=external_ref_ids,
        metadata=metadata,
    )


# 将软件运行标记为正在执行，并记录开始时间。
def start_software_run(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
) -> SoftwareRun | None:
    return SoftwareRunManager.update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run_id,
        {
            "lifecycle_status": "running",
            "started_at": _now(),
        },
    )


# 将软件运行标记为完成，并记录完成时间。
def complete_software_run(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
) -> SoftwareRun | None:
    return SoftwareRunManager.update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run_id,
        {
            "lifecycle_status": "completed",
            "completed_at": _now(),
        },
    )


# 将软件运行标记为失败，并把失败原因写进 metadata，便于后续诊断。
def fail_software_run(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
    reason: str,
) -> SoftwareRun | None:
    return SoftwareRunManager.update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run_id,
        {
            "lifecycle_status": "failed",
            "completed_at": _now(),
            "metadata": {"failure_reason": reason},
        },
    )


# 创建一个配置版本，用来记录一次 namelist、static driver 或其它配置快照。
def create_config_version(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    *,
    config_type: str,
    config_version_id: str | None = None,
    name: str | None = None,
    description: str = "",
    parent_config_version_id: str | None = None,
    lifecycle_status: str = "draft",
    config_artifact_ids: list[str] | None = None,
    validation_artifact_ids: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> ConfigVersion:
    return ConfigVersionManager.create_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        config_version_id or new_config_version_id(),
        config_type=config_type,
        name=name,
        description=description,
        parent_config_version_id=parent_config_version_id,
        lifecycle_status=lifecycle_status,
        config_artifact_ids=config_artifact_ids,
        validation_artifact_ids=validation_artifact_ids,
        metadata=metadata,
    )


# 读取一个配置版本，用于工具从生命周期记录中查找配置文件位置。
def get_config_version(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    config_version_id: str,
) -> ConfigVersion | None:
    return ConfigVersionManager.get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        config_version_id,
    )


# 列出一个 SimulationCase 下的全部配置版本，并按更新时间从新到旧排序。
def list_config_versions(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
) -> list[ConfigVersion]:
    config_versions: list[ConfigVersion] = []
    for config_version_id in ConfigVersionManager.list_config_versions(
        project_id,
        conversation_id,
        simulation_case_id,
    ):
        config_version = ConfigVersionManager.get_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
        )
        if config_version is not None:
            config_versions.append(config_version)
    return sorted(
        config_versions,
        key=lambda item: item.updated_at or item.created_at or "",
        reverse=True,
    )


# 读取一个 Artifact，常用于从 ConfigVersion 追踪到真实配置文件。
def get_artifact(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    artifact_id: str,
) -> Artifact | None:
    return ArtifactManager.get_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact_id,
    )


# 返回一个 ConfigVersion 独占的配置 Artifact 目录，避免不同版本相互覆盖。
def config_version_artifact_dir(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    config_type: str,
    config_version_id: str,
) -> Path:
    ConfigVersionManager._validate_config_type(config_type)
    ConfigVersionManager._validate_config_version_id(config_version_id)
    return ArtifactManager.ensure_storage_dir(
        project_id,
        conversation_id,
        simulation_case_id,
        "configs",
        config_version_id,
    )


# 从最近的配置版本中解析配置目录，替代旧的进程内隐藏缓存。
def latest_config_dir(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    *,
    artifact_types: list[str] | None = None,
) -> str:
    allowed_types = set(artifact_types or [])
    for config_version in list_config_versions(
        project_id,
        conversation_id,
        simulation_case_id,
    ):
        for artifact_id in config_version.config_artifact_ids:
            artifact = get_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                artifact_id,
            )
            if artifact is None:
                continue
            if allowed_types and artifact.artifact_type not in allowed_types:
                continue
            for location in artifact.locations:
                if location.get("kind") not in {"local_file", "local_directory"}:
                    continue
                raw_path = str(location.get("path") or "").strip()
                if not raw_path:
                    continue
                path = Path(raw_path)
                if path.is_dir():
                    return str(path)
                return str(path.parent)
    return ""


# 更新配置版本状态，例如 draft、validated 或 active。
def update_config_version_status(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    config_version_id: str,
    lifecycle_status: str,
) -> ConfigVersion | None:
    return ConfigVersionManager.update_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        config_version_id,
        {"lifecycle_status": lifecycle_status},
    )


# 开始一次 ConfigVersion 校验；状态从 draft 或 rejected 进入 validating。
def begin_config_version_validation(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    config_version_id: str,
) -> ConfigVersion | None:
    return ConfigVersionManager.begin_validation(
        project_id,
        conversation_id,
        simulation_case_id,
        config_version_id,
    )


# 登记校验报告 Artifact，并把 ConfigVersion 切换为 validated 或 rejected。
def record_config_version_validation(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    config_version_id: str,
    validation_artifact_id: str,
    *,
    passed: bool,
) -> ConfigVersion | None:
    return ConfigVersionManager.record_validation_result(
        project_id,
        conversation_id,
        simulation_case_id,
        config_version_id,
        validation_artifact_id,
        passed=passed,
    )


# 激活已通过校验的配置版本；同类型旧 active 版本自动变为 superseded。
def activate_config_version(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    config_version_id: str,
) -> ConfigVersion | None:
    return ConfigVersionManager.activate_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        config_version_id,
    )


# 注册一个产物，可以是本地文件、远程路径、目录或一组相关文件。
def register_artifact(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    *,
    artifact_id: str | None = None,
    name: str | None = None,
    description: str = "",
    artifact_type: str = "",
    workflow_step_id: str | None = None,
    locations: list[dict[str, Any]] | None = None,
    lifecycle_status: str = "registered",
    source: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> Artifact:
    return ArtifactManager.create_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact_id or new_artifact_id(),
        name=name,
        description=description,
        artifact_type=artifact_type,
        workflow_step_id=workflow_step_id,
        locations=locations,
        lifecycle_status=lifecycle_status,
        source=source,
        metadata=metadata,
    )


# 读取一个 SimulationCase 下登记的产物，可按 artifact_type 过滤。
def list_artifacts(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    artifact_type: str | None = None,
) -> list[Artifact]:
    return ArtifactManager.list_artifacts(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact_type=artifact_type,
    )


# 对一个产物做基础存在性检查，主要检查本地文件和本地目录。
def verify_artifact(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    artifact_id: str,
) -> dict[str, Any]:
    return ArtifactManager.verify_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact_id,
    )
