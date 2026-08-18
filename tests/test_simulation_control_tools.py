"""SimulationCase 和 WorkflowStep 主链路测试。"""

from __future__ import annotations

import json

import pytest

from agent.provider.base import ToolCall
from agent.records.simulation_records import (
    create_workflow_steps as create_workflow_step_records,
)
from agent.records.agent_run_records import start_agent_run
from agent.records.agent_run_records import complete_agent_run
from agent.runtime import WPAgent
from agent.runtime_core.lifecycle_context import (
    RuntimeLifecycleState,
    load_lifecycle_state,
    persist_lifecycle_state,
    remember_lifecycle_ids,
)
from agent.runtime_core.workflow_recovery import (
    block_active_workflow_step_for_tool_error,
)
from agent.tools.group_registry import get_tool_names_for_groups
from agent.tools.simulation_control.tools import (
    _handle_create_simulation_case,
    _handle_create_workflow_steps,
    _handle_get_simulation_case,
    _handle_list_workflow_steps,
    _handle_set_runtime_context,
    _handle_update_workflow_step_status,
)
from agent.tools.wrf.tools import _MAX_CONSECUTIVE_REAL_FAILURES, _handle_run_wrf
from app.common.conversation import ConversationManager
from app.common.context import RuntimeContextManager
from app.common.agent_run import AgentRunManager
from app.common.project import ProjectManager
from app.common.state import StateManager
from app.common.trace import TraceManager
from app.common.simulation_case import SimulationCaseManager
from app.common.software_run import SoftwareRunManager
from app.common.workflow_step import WorkflowStepManager


# 为每个测试建立独立的数据目录，并创建主链路所需的 Project 和 Conversation。
def _prepare_scope(tmp_path, monkeypatch) -> tuple[str, str]:
    monkeypatch.setattr(StateManager, "_projects_root", tmp_path / "projects")
    project_id = "project_test"
    conversation_id = "conversation_test"
    ProjectManager.create_project(project_id, name="测试项目")
    ConversationManager.create_conversation(
        project_id,
        conversation_id,
        title="测试对话",
    )
    return project_id, conversation_id


# 验证规划工具可以完整创建 SimulationCase 和有依赖关系的 WorkflowStep。
def test_simulation_planning_creation_chain(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)

    case_result = json.loads(_handle_create_simulation_case.entrypoint(
        title="成都高温模拟",
        objective="完成一次 WRF 数值模拟",
        metadata_json=json.dumps({"simulation_type": "wrf"}),
        project_id=project_id,
        conversation_id=conversation_id,
    ))
    assert case_result["status"] == "ok"
    simulation_case_id = case_result["simulation_case_id"]

    steps_result = json.loads(_handle_create_workflow_steps.entrypoint(
        steps_json=json.dumps([
            {
                "title": "数据准备",
                "description": "准备 WRF 输入数据",
                "skill_refs": ["data-preparation"],
            },
            {
                "title": "配置生成",
                "description": "生成 WRF namelist",
                "skill_refs": ["wrf-namelist-generation"],
            },
        ]),
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert steps_result["status"] == "ok"
    assert len(steps_result["workflow_steps"]) == 2
    first_step, second_step = steps_result["workflow_steps"]
    assert second_step["depends_on_step_ids"] == [first_step["workflow_step_id"]]
    assert steps_result["workflow_step_id"] == first_step["workflow_step_id"]

    case_after_steps = json.loads(_handle_get_simulation_case.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert case_after_steps["simulation_case"]["lifecycle_status"] == "ready"

    running_result = json.loads(_handle_update_workflow_step_status.entrypoint(
        lifecycle_status="running",
        status_reason="开始执行数据准备",
        workflow_step_id=first_step["workflow_step_id"],
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert running_result["status"] == "ok"
    case_after_running = json.loads(_handle_get_simulation_case.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert case_after_running["simulation_case"]["lifecycle_status"] == "running"

    completed_result = json.loads(_handle_update_workflow_step_status.entrypoint(
        lifecycle_status="completed",
        status_reason="数据准备已完成，输入文件已登记",
        workflow_step_id=first_step["workflow_step_id"],
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert completed_result["status"] == "ok"
    assert completed_result["active_workflow_step_id"] == second_step["workflow_step_id"]
    assert completed_result["next_workflow_step_id"] == second_step["workflow_step_id"]
    assert completed_result["recommended_next_skill"] == "wrf-namelist-generation"
    assert "配置生成" in completed_result["simulation_case"]["metadata"]["status_reason"]

    second_running_result = json.loads(_handle_update_workflow_step_status.entrypoint(
        lifecycle_status="running",
        status_reason="开始生成 WRF 配置",
        workflow_step_id=second_step["workflow_step_id"],
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert second_running_result["status"] == "ok"

    blocked_result = json.loads(_handle_update_workflow_step_status.entrypoint(
        lifecycle_status="blocked",
        status_reason="输入数据缺失，需要恢复处理",
        workflow_step_id=second_step["workflow_step_id"],
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert blocked_result["status"] == "ok"

    failed_result = json.loads(_handle_update_workflow_step_status.entrypoint(
        lifecycle_status="failed",
        status_reason="恢复后确认输入数据不可获得",
        workflow_step_id=second_step["workflow_step_id"],
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert failed_result["status"] == "ok"
    case_after_failed = json.loads(_handle_get_simulation_case.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert case_after_failed["simulation_case"]["lifecycle_status"] == "blocked"

    listed = json.loads(_handle_list_workflow_steps.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert listed["count"] == 2

    lifecycle_state = RuntimeLifecycleState(
        project_id=project_id,
        conversation_id=conversation_id,
    )
    remember_lifecycle_ids(lifecycle_state, case_result)
    remember_lifecycle_ids(lifecycle_state, completed_result)
    assert lifecycle_state.simulation_case_id == simulation_case_id
    assert lifecycle_state.workflow_step_id == second_step["workflow_step_id"]

    agent_run, _trace = start_agent_run(project_id, conversation_id)
    runtime = WPAgent.__new__(WPAgent)
    runtime._lifecycle_state = lifecycle_state
    runtime._active_agent_run_id = agent_run.agent_run_id
    runtime._update_agent_run_lifecycle_scope()

    updated_run = AgentRunManager.get_agent_run(
        project_id,
        conversation_id,
        agent_run.agent_run_id,
    )
    updated_trace = TraceManager.get_trace(
        project_id,
        conversation_id,
        agent_run.agent_run_id,
    )
    assert updated_run is not None
    assert updated_trace is not None
    assert updated_run.simulation_case_id == simulation_case_id
    assert updated_run.workflow_step_id == second_step["workflow_step_id"]
    assert updated_trace.simulation_case_id == simulation_case_id
    assert updated_trace.workflow_step_id == second_step["workflow_step_id"]


# 验证只有拥有业务状态的工具明确声明后，Runtime 才阻塞原有步骤。
def test_declared_business_tool_error_blocks_current_workflow_step(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    case_result = json.loads(_handle_create_simulation_case.entrypoint(
        title="工具错误恢复测试",
        objective="验证恢复路由",
        project_id=project_id,
        conversation_id=conversation_id,
    ))
    simulation_case_id = case_result["simulation_case_id"]
    steps_result = json.loads(_handle_create_workflow_steps.entrypoint(
        steps_json=json.dumps([{"title": "远程环境检查"}]),
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    workflow_step_id = steps_result["workflow_step_id"]
    running_result = json.loads(_handle_update_workflow_step_status.entrypoint(
        lifecycle_status="running",
        status_reason="开始检查远程环境",
        workflow_step_id=workflow_step_id,
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert running_result["status"] == "ok"

    reason = block_active_workflow_step_for_tool_error(
        RuntimeLifecycleState(
            project_id=project_id,
            conversation_id=conversation_id,
            simulation_case_id=simulation_case_id,
            workflow_step_id=workflow_step_id,
        ),
        tool_name="check_remote_env",
        result_str=json.dumps({
            "status": "error",
            "error": "连接超时",
            "affects_workflow": True,
        }),
    )

    assert reason == "工具 check_remote_env 失败: 连接超时"
    step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
    )
    case = json.loads(_handle_get_simulation_case.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    assert step is not None
    assert step.lifecycle_status == "blocked"
    assert step.status_reason == reason
    assert case["simulation_case"]["lifecycle_status"] == "blocked"


# 验证只读检查失败不会污染业务步骤和 SimulationCase 状态。
def test_read_only_tool_error_does_not_block_workflow_step(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    case_result = json.loads(_handle_create_simulation_case.entrypoint(
        title="只读取证测试",
        objective="验证只读失败不修改生命周期",
        project_id=project_id,
        conversation_id=conversation_id,
    ))
    simulation_case_id = case_result["simulation_case_id"]
    steps_result = json.loads(_handle_create_workflow_steps.entrypoint(
        steps_json=json.dumps([{"title": "输出验证"}]),
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    workflow_step_id = steps_result["workflow_step_id"]
    _handle_update_workflow_step_status.entrypoint(
        lifecycle_status="running",
        status_reason="开始验证",
        workflow_step_id=workflow_step_id,
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    )

    reason = block_active_workflow_step_for_tool_error(
        RuntimeLifecycleState(
            project_id=project_id,
            conversation_id=conversation_id,
            simulation_case_id=simulation_case_id,
            workflow_step_id=workflow_step_id,
        ),
        tool_name="inspect_wrfout",
        result_str=json.dumps({
            "status": "failed",
            "error": "文件不存在",
            "affects_workflow": False,
        }),
    )

    step = WorkflowStepManager.get_workflow_step(
        project_id, conversation_id, simulation_case_id, workflow_step_id
    )
    assert reason is None
    assert step is not None
    assert step.lifecycle_status == "running"


# 验证 create_workflow_steps 只接受已定义的 steps_json 业务字段。
@pytest.mark.parametrize(
    ("definition", "error_fragment"),
    [
        (
            {"title": "数据准备", "workflow_step_id": "step_invented"},
            "不允许的字段",
        ),
        (
            {"title": "数据准备", "order_index": 99},
            "不允许的字段",
        ),
        (
            {"title": "数据准备", "skill_refs": "data-preparation"},
            "skill_refs",
        ),
        (
            {"title": "数据准备", "lifecycle_status": "unknown"},
            "lifecycle_status",
        ),
        (
            {"title": 123},
            "title",
        ),
    ],
)
def test_create_workflow_steps_rejects_invalid_contract(
    tmp_path,
    monkeypatch,
    definition,
    error_fragment,
):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    case_result = json.loads(_handle_create_simulation_case.entrypoint(
        title="测试案例",
        objective="测试 steps_json 契约",
        project_id=project_id,
        conversation_id=conversation_id,
    ))

    result = json.loads(_handle_create_workflow_steps.entrypoint(
        steps_json=json.dumps([definition]),
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=case_result["simulation_case_id"],
    ))

    assert result["status"] == "error"
    assert error_fragment in result["error"]


# 验证记录层即使被绕过工具直接调用，也会拒绝系统管理字段。
def test_workflow_step_records_reject_system_managed_fields():
    with pytest.raises(ValueError, match="不允许的字段"):
        create_workflow_step_records(
            "project_missing",
            "conversation_missing",
            "simulation_case_missing",
            [{"title": "数据准备", "workflow_step_id": "step_invented"}],
        )


# 验证持久化管理层不会写入非法的 WorkflowStep 生命周期状态。
def test_workflow_step_manager_rejects_invalid_lifecycle_status(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    case_result = json.loads(_handle_create_simulation_case.entrypoint(
        title="测试案例",
        objective="测试 WorkflowStep 记录校验",
        project_id=project_id,
        conversation_id=conversation_id,
    ))

    with pytest.raises(ValueError, match="不支持的 WorkflowStep 状态"):
        WorkflowStepManager.create_workflow_step(
            project_id,
            conversation_id,
            case_result["simulation_case_id"],
            "step_test",
            1,
            title="数据准备",
            lifecycle_status="unknown",
        )

    with pytest.raises(ValueError, match="metadata 必须是对象"):
        WorkflowStepManager.create_workflow_step(
            project_id,
            conversation_id,
            case_result["simulation_case_id"],
            "step_metadata_test",
            1,
            title="数据准备",
            metadata=[],
        )


# 验证 Runtime 会把可信的当前范围注入工具参数，并覆盖 LLM 编造的 Project 范围。
def test_runtime_injects_lifecycle_scope_into_simulation_tool():
    runtime = WPAgent.__new__(WPAgent)
    runtime._lifecycle_state = RuntimeLifecycleState(
        project_id="project_real",
        conversation_id="conversation_real",
        simulation_case_id="sim_real",
    )
    tool_call = ToolCall(
        id="call_1",
        name="create_workflow_steps",
        input={"steps_json": "[]", "project_id": "project_invented"},
    )

    runtime._inject_lifecycle_tool_args(tool_call, _handle_create_workflow_steps)

    assert tool_call.input["project_id"] == "project_real"
    assert tool_call.input["conversation_id"] == "conversation_real"
    assert tool_call.input["simulation_case_id"] == "sim_real"


def test_runtime_create_case_does_not_inherit_current_case(
    tmp_path,
    monkeypatch,
):
    """Creating a Case keeps conversation scope but switches away from the old Case."""
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    old_case = json.loads(_handle_create_simulation_case.entrypoint(
        title="已完成的 WRF 案例",
        objective="旧案例",
        lifecycle_status="completed",
        project_id=project_id,
        conversation_id=conversation_id,
    ))
    runtime = WPAgent.__new__(WPAgent)
    runtime._lifecycle_state = RuntimeLifecycleState(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=old_case["simulation_case_id"],
        workflow_step_id="step_from_old_case",
    )
    runtime._active_agent_run_id = None
    tool_call = ToolCall(
        id="call_create_new_case",
        name="create_simulation_case",
        input={
            "title": "新的 PALM 案例",
            "objective": "使用上游 WRF Artifact 运行 PALM",
        },
    )

    runtime._inject_lifecycle_tool_args(
        tool_call,
        _handle_create_simulation_case,
    )

    assert tool_call.input["project_id"] == project_id
    assert tool_call.input["conversation_id"] == conversation_id
    assert "simulation_case_id" not in tool_call.input

    result = _handle_create_simulation_case.entrypoint(**tool_call.input)
    payload = json.loads(result)
    assert payload["status"] == "ok"
    assert payload["action"] == "created"
    assert payload["simulation_case_id"] != old_case["simulation_case_id"]

    runtime._remember_tool_context_ids(tool_call, result)
    assert runtime._lifecycle_state.simulation_case_id == payload[
        "simulation_case_id"
    ]
    assert runtime._lifecycle_state.workflow_step_id is None


# 验证切换 RuntimeContext 时，旧 WorkflowStep 不会被自动补进参数。
def test_runtime_set_context_does_not_inherit_old_workflow_step():
    runtime = WPAgent.__new__(WPAgent)
    runtime._lifecycle_state = RuntimeLifecycleState(
        project_id="project_real",
        conversation_id="conversation_real",
        simulation_case_id="sim_old",
        workflow_step_id="step_old",
    )
    tool_call = ToolCall(
        id="call_set_context",
        name="set_runtime_context",
        input={"simulation_case_id": "sim_new"},
    )

    runtime._inject_lifecycle_tool_args(tool_call, _handle_set_runtime_context)

    assert tool_call.input["project_id"] == "project_real"
    assert tool_call.input["conversation_id"] == "conversation_real"
    assert tool_call.input["simulation_case_id"] == "sim_new"
    assert "workflow_step_id" not in tool_call.input


def test_terminal_case_rejects_new_workflow_steps(tmp_path, monkeypatch):
    """A completed Case cannot be silently extended with another workflow."""
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    case = json.loads(_handle_create_simulation_case.entrypoint(
        title="已完成案例",
        objective="终态案例",
        lifecycle_status="completed",
        project_id=project_id,
        conversation_id=conversation_id,
    ))

    result = json.loads(_handle_create_workflow_steps.entrypoint(
        steps_json=json.dumps([{"title": "不应创建的 PALM 步骤"}]),
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=case["simulation_case_id"],
    ))

    assert result["status"] == "error"
    assert "不能向终态 SimulationCase" in result["error"]
    assert WorkflowStepManager.list_workflow_steps(
        project_id,
        conversation_id,
        case["simulation_case_id"],
    ) == []


# 验证 Runtime 会把 LLM 传入的 none/null 等占位 ID 当成缺失值处理。
def test_runtime_replaces_placeholder_lifecycle_ids():
    runtime = WPAgent.__new__(WPAgent)
    runtime._lifecycle_state = RuntimeLifecycleState(
        project_id="project_real",
        conversation_id="conversation_real",
        simulation_case_id="sim_real",
        workflow_step_id="step_real",
    )
    tool_call = ToolCall(
        id="call_placeholder",
        name="update_workflow_step_status",
        input={
            "lifecycle_status": "running",
            "status_reason": "test",
            "simulation_case_id": "none",
            "workflow_step_id": "null",
        },
    )

    runtime._inject_lifecycle_tool_args(tool_call, _handle_update_workflow_step_status)

    assert tool_call.input["simulation_case_id"] == "sim_real"
    assert tool_call.input["workflow_step_id"] == "step_real"


# 验证创建 SimulationCase 时传入 none 不会真实创建 simulation_cases/none。
def test_create_simulation_case_treats_none_as_missing_id(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)

    result = json.loads(_handle_create_simulation_case.entrypoint(
        title="占位 ID 测试",
        objective="验证 none 不会落盘",
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id="none",
    ))

    assert result["status"] == "ok"
    assert result["simulation_case_id"].startswith("sim_")
    assert result["simulation_case_id"] != "none"
    with pytest.raises(ValueError, match="占位值"):
        SimulationCaseManager.get_simulation_case(project_id, conversation_id, "none")


# 验证 AgentRun 结束时会把当前阻塞的业务步骤同步回 SimulationCase。
def test_complete_agent_run_syncs_blocked_business_lifecycle(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    case_result = json.loads(_handle_create_simulation_case.entrypoint(
        title="业务状态同步",
        objective="验证 AgentRun 完成时同步 blocked",
        project_id=project_id,
        conversation_id=conversation_id,
    ))
    simulation_case_id = case_result["simulation_case_id"]
    steps_result = json.loads(_handle_create_workflow_steps.entrypoint(
        steps_json=json.dumps([{"title": "WRF 执行"}]),
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    workflow_step_id = steps_result["workflow_step_id"]
    json.loads(_handle_update_workflow_step_status.entrypoint(
        lifecycle_status="running",
        status_reason="开始执行",
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
    ))
    json.loads(_handle_update_workflow_step_status.entrypoint(
        lifecycle_status="blocked",
        status_reason="WRF 连续失败，需要用户决策",
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
    ))
    # 模拟后续代码错误地把案例切回 running，complete_agent_run 应收口为 blocked。
    SimulationCaseManager.update_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
        {"lifecycle_status": "running"},
    )
    agent_run, _trace = start_agent_run(
        project_id,
        conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
    )

    complete_agent_run(
        project_id,
        conversation_id,
        agent_run.agent_run_id,
        result_summary="当前 WRF 执行阻塞。",
    )

    simulation_case = SimulationCaseManager.get_simulation_case(
        project_id, conversation_id, simulation_case_id
    )
    assert simulation_case is not None
    assert simulation_case.lifecycle_status == "blocked"
    updated_run = AgentRunManager.get_agent_run(
        project_id, conversation_id, agent_run.agent_run_id
    )
    assert updated_run is not None
    assert updated_run.metadata["business_lifecycle"]["workflow_step_status"] == "blocked"


# 验证同一 WRF 执行步骤连续失败后，run_wrf 会拒绝继续盲目重跑。
def test_run_wrf_rejects_after_repeated_real_failures(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    case_result = json.loads(_handle_create_simulation_case.entrypoint(
        title="WRF 重复失败闸门",
        objective="验证连续失败后停止盲目重试",
        project_id=project_id,
        conversation_id=conversation_id,
    ))
    simulation_case_id = case_result["simulation_case_id"]
    steps_result = json.loads(_handle_create_workflow_steps.entrypoint(
        steps_json=json.dumps([{"title": "WRF 执行"}]),
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
    ))
    workflow_step_id = steps_result["workflow_step_id"]

    for index in range(_MAX_CONSECUTIVE_REAL_FAILURES):
        SoftwareRunManager.create_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
            f"swrun_failed_{index}",
            "WRF",
            lifecycle_status="failed",
            metadata={
                "mode": "real",
                "stage": "wrf",
                "failure_reason": "MPI abort",
            },
        )

    result = json.loads(_handle_run_wrf.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        mode="real",
    ))

    assert result["status"] == "rejected"
    assert result["stage"] == "repeat_failure_guard"
    assert len(result["failed_runs"]) == _MAX_CONSECUTIVE_REAL_FAILURES
    assert "diagnose_rsl_log" in " ".join(result["required_before_next_run"])


# 验证 simulation-planning 能通过 tool group 真正获得生命周期工具。
def test_simulation_control_group_exposes_creation_tools():
    tool_names = set(get_tool_names_for_groups(["simulation_control"]))
    assert "create_simulation_case" in tool_names
    assert "create_workflow_steps" in tool_names
    assert "set_runtime_context" in tool_names
    assert "update_workflow_step_status" in tool_names


# 验证 Runtime 可以显式切换到另一个 SimulationCase 和 WorkflowStep。
def test_set_runtime_context_switches_active_case_and_step(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    wrf_case = json.loads(_handle_create_simulation_case.entrypoint(
        title="WRF 上游案例",
        objective="已完成 WRF",
        lifecycle_status="running",
        project_id=project_id,
        conversation_id=conversation_id,
    ))
    wrf_steps = json.loads(_handle_create_workflow_steps.entrypoint(
        steps_json=json.dumps([{"title": "WRF 输出验证"}]),
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=wrf_case["simulation_case_id"],
    ))
    palm_case = json.loads(_handle_create_simulation_case.entrypoint(
        title="PALM 下游案例",
        objective="使用 WRF 结果运行 PALM",
        project_id=project_id,
        conversation_id=conversation_id,
    ))
    palm_steps = json.loads(_handle_create_workflow_steps.entrypoint(
        steps_json=json.dumps([{"title": "PALMPY 静态驱动"}]),
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=palm_case["simulation_case_id"],
    ))

    persist_lifecycle_state(
        RuntimeLifecycleState(
            project_id=project_id,
            conversation_id=conversation_id,
            simulation_case_id=wrf_case["simulation_case_id"],
            workflow_step_id=wrf_steps["workflow_step_id"],
        ),
        active_skill_names=["wrf-output-validation"],
        active_tool_groups=["wrf"],
    )
    result = json.loads(_handle_set_runtime_context.entrypoint(
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=palm_case["simulation_case_id"],
        workflow_step_id=palm_steps["workflow_step_id"],
    ))

    assert result["status"] == "ok"
    assert result["action"] == "activated"
    assert result["active_simulation_case_id"] == palm_case["simulation_case_id"]
    assert result["active_workflow_step_id"] == palm_steps["workflow_step_id"]
    assert (
        ConversationManager.get_conversation(project_id, conversation_id)
        .active_simulation_case_id
        == palm_case["simulation_case_id"]
    )
    assert (
        SimulationCaseManager.get_simulation_case(
            project_id,
            conversation_id,
            palm_case["simulation_case_id"],
        ).active_workflow_step_id
        == palm_steps["workflow_step_id"]
    )
    context = RuntimeContextManager.get_context(project_id, conversation_id)
    assert context.simulation_case_id == palm_case["simulation_case_id"]
    assert context.workflow_step_id == palm_steps["workflow_step_id"]


# 验证 RuntimeContext 是 Conversation 级别的，不会在同一 Project 的不同对话间串用。
def test_runtime_context_is_scoped_by_conversation(tmp_path, monkeypatch):
    project_id, conversation_a = _prepare_scope(tmp_path, monkeypatch)
    conversation_b = "conversation_other"
    ConversationManager.create_conversation(
        project_id,
        conversation_b,
        title="另一个对话",
    )

    case_a = json.loads(_handle_create_simulation_case.entrypoint(
        title="对话 A 模拟",
        objective="A",
        project_id=project_id,
        conversation_id=conversation_a,
    ))
    case_b = json.loads(_handle_create_simulation_case.entrypoint(
        title="对话 B 模拟",
        objective="B",
        project_id=project_id,
        conversation_id=conversation_b,
    ))

    persist_lifecycle_state(
        RuntimeLifecycleState(
            project_id=project_id,
            conversation_id=conversation_a,
            simulation_case_id=case_a["simulation_case_id"],
        ),
        active_skill_names=["simulation-planning"],
        active_tool_groups=["simulation_control"],
    )
    persist_lifecycle_state(
        RuntimeLifecycleState(
            project_id=project_id,
            conversation_id=conversation_b,
            simulation_case_id=case_b["simulation_case_id"],
        ),
        active_skill_names=["simulation-planning"],
        active_tool_groups=["simulation_control"],
    )

    loaded_a = load_lifecycle_state(project_id, conversation_a)
    loaded_b = load_lifecycle_state(project_id, conversation_b)

    assert loaded_a.simulation_case_id == case_a["simulation_case_id"]
    assert loaded_b.simulation_case_id == case_b["simulation_case_id"]
    assert loaded_a.simulation_case_id != loaded_b.simulation_case_id
