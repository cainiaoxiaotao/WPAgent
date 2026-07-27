"""AgentRun and Trace records used by the runtime.

This module gives runtime code a simple way to create one AgentRun, attach a
Trace to it, append events, stream events back to the frontend, and mark the run
as completed, failed, cancelled, or orphaned.
"""

from __future__ import annotations

from datetime import datetime
from secrets import token_hex
import threading
from typing import Any, Callable

from agent.evolution.utils import redact
from app.common.agent_run import AgentRunManager
from app.common.conversation import ConversationManager
from app.common.models import AgentRun, Trace, TraceEvent
from app.common.project import ProjectManager
from app.common.trace import TraceManager


TERMINAL_STATUSES = {"completed", "failed", "cancelled", "orphaned"}
ACTIVE_STATUSES = {"queued", "running", "cancelling"}

Emit = Callable[[dict[str, Any]], None]
RegisterCancel = Callable[[Callable[[], None]], None]
Runner = Callable[[Emit, RegisterCancel], Any]


# 生成当前时间字符串，统一写入运行记录的时间字段。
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


# 生成一次 Agent 后台运行的 ID。
def new_agent_run_id() -> str:
    return _new_id("arun")


# 生成一次 Agent 轨迹记录的 ID。
def new_trace_id() -> str:
    return _new_id("trace")


# 把 TraceEvent 转成前端事件流更容易消费的格式。
def _trace_event_to_stream_event(event: TraceEvent) -> dict[str, Any]:
    return {
        "event_id": event.sequence,
        "timestamp": event.timestamp,
        "type": event.event_type,
        "data": event.payload,
    }


# 计算一个 AgentRun 当前最后一条事件的序号。
def _last_event_id(
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
) -> int:
    events = TraceManager.read_events(project_id, conversation_id, agent_run_id)
    if not events:
        return 0
    return max(event.sequence for event in events)


# 把 AgentRun 模型转成 API 和运行控制层常用的字典。
def agent_run_to_record(agent_run: AgentRun) -> dict[str, Any]:
    return {
        "schema_version": agent_run.schema_version,
        "agent_run_id": agent_run.agent_run_id,
        "project_id": agent_run.project_id,
        "conversation_id": agent_run.conversation_id,
        "simulation_case_id": agent_run.simulation_case_id,
        "workflow_step_id": agent_run.workflow_step_id,
        "status": agent_run.lifecycle_status,
        "trigger_type": agent_run.trigger_type,
        "trace_id": agent_run.trace_id,
        "result_summary": agent_run.result_summary,
        "error": agent_run.error,
        "metadata": agent_run.metadata,
        "created_at": agent_run.created_at,
        "updated_at": agent_run.updated_at,
        "started_at": agent_run.started_at,
        "finished_at": agent_run.completed_at,
        "last_event_id": _last_event_id(
            agent_run.project_id,
            agent_run.conversation_id,
            agent_run.agent_run_id,
        ),
    }


# 创建一条 AgentRun，并同时创建它对应的 Trace。
def start_agent_run(
    project_id: str,
    conversation_id: str,
    *,
    agent_run_id: str | None = None,
    trace_id: str | None = None,
    simulation_case_id: str | None = None,
    workflow_step_id: str | None = None,
    trigger_type: str = "user_message",
    lifecycle_status: str = "running",
    metadata: dict[str, Any] | None = None,
) -> tuple[AgentRun, Trace]:
    resolved_agent_run_id = agent_run_id or new_agent_run_id()
    resolved_trace_id = trace_id or new_trace_id()

    agent_run = AgentRunManager.create_agent_run(
        project_id,
        conversation_id,
        resolved_agent_run_id,
        metadata=metadata,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
        lifecycle_status=lifecycle_status,
        trigger_type=trigger_type,
        trace_id=resolved_trace_id,
    )
    trace = TraceManager.create_trace(
        project_id,
        conversation_id,
        resolved_agent_run_id,
        resolved_trace_id,
        simulation_case_id=simulation_case_id,
        workflow_step_id=workflow_step_id,
    )
    append_trace_event(
        project_id,
        conversation_id,
        resolved_agent_run_id,
        "agent_run_started",
        "agent_run_records",
        {
            "trigger_type": trigger_type,
            "simulation_case_id": simulation_case_id,
            "workflow_step_id": workflow_step_id,
            "lifecycle_status": lifecycle_status,
        },
    )
    return agent_run, trace


# 读取一条 AgentRun，通常用于恢复运行状态或给 API 返回详情。
def get_agent_run(
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
) -> AgentRun | None:
    return AgentRunManager.get_agent_run(project_id, conversation_id, agent_run_id)


# 列出一个 Conversation 下的所有 AgentRun ID。
def list_agent_runs(project_id: str, conversation_id: str) -> list[str]:
    return AgentRunManager.list_agent_runs(project_id, conversation_id)


# 给当前 AgentRun 追加一条 TraceEvent，用来记录关键运行节点。
def append_trace_event(
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
    event_type: str,
    source: str,
    payload: dict[str, Any] | None = None,
) -> TraceEvent:
    return TraceManager.append_event(
        project_id,
        conversation_id,
        agent_run_id,
        event_type,
        source,
        redact(payload or {}),
    )


# 读取一个 AgentRun 的全部 TraceEvent，按发生顺序返回。
def read_trace_events(
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
) -> list[TraceEvent]:
    return TraceManager.read_events(project_id, conversation_id, agent_run_id)


# 将 AgentRun 标记为完成，并顺手写入一条完成事件。
def _sync_business_lifecycle_for_agent_run(
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
) -> dict[str, Any]:
    """Keep SimulationCase status aligned with the active WorkflowStep."""
    agent_run = AgentRunManager.get_agent_run(project_id, conversation_id, agent_run_id)
    if agent_run is None or not agent_run.simulation_case_id:
        return {}

    try:
        from app.common.simulation_case import SimulationCaseManager
        from app.common.workflow_step import WorkflowStepManager

        simulation_case = SimulationCaseManager.get_simulation_case(
            project_id,
            conversation_id,
            agent_run.simulation_case_id,
        )
        if simulation_case is None:
            return {}

        workflow_step = None
        if agent_run.workflow_step_id:
            workflow_step = WorkflowStepManager.get_workflow_step(
                project_id,
                conversation_id,
                agent_run.simulation_case_id,
                agent_run.workflow_step_id,
            )

        target_case_status = ""
        status_reason = ""
        if workflow_step is not None:
            if workflow_step.lifecycle_status in {"blocked", "failed"}:
                target_case_status = "blocked"
                status_reason = (
                    workflow_step.status_reason
                    or f"当前 WorkflowStep 为 {workflow_step.lifecycle_status}。"
                )
            elif workflow_step.lifecycle_status == "running":
                target_case_status = "running"
                status_reason = (
                    workflow_step.status_reason
                    or "AgentRun 结束时仍有 WorkflowStep 正在执行。"
                )

        if (
            target_case_status
            and simulation_case.lifecycle_status not in {"completed", "failed", "cancelled"}
            and simulation_case.lifecycle_status != target_case_status
        ):
            SimulationCaseManager.update_simulation_case(
                project_id,
                conversation_id,
                agent_run.simulation_case_id,
                {
                    "lifecycle_status": target_case_status,
                    "metadata": {
                        "status_reason": status_reason,
                        "last_agent_run_id": agent_run_id,
                        "last_business_sync_at": _now(),
                    },
                },
            )
            simulation_case = SimulationCaseManager.get_simulation_case(
                project_id,
                conversation_id,
                agent_run.simulation_case_id,
            )

        return {
            "simulation_case_id": agent_run.simulation_case_id,
            "workflow_step_id": agent_run.workflow_step_id,
            "simulation_case_status": (
                simulation_case.lifecycle_status if simulation_case else None
            ),
            "workflow_step_status": (
                workflow_step.lifecycle_status if workflow_step else None
            ),
            "status_reason": status_reason,
        }
    except Exception as exc:
        return {"sync_error": str(exc)}


def complete_agent_run(
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
    *,
    result_summary: str = "",
) -> AgentRun | None:
    append_trace_event(
        project_id,
        conversation_id,
        agent_run_id,
        "agent_run_completed",
        "agent_run_records",
        {"result_summary": result_summary},
    )
    business_lifecycle = _sync_business_lifecycle_for_agent_run(
        project_id,
        conversation_id,
        agent_run_id,
    )
    if business_lifecycle:
        AgentRunManager.update_agent_run(
            project_id,
            conversation_id,
            agent_run_id,
            {"metadata": {"business_lifecycle": business_lifecycle}},
        )
    return AgentRunManager.complete_agent_run(
        project_id,
        conversation_id,
        agent_run_id,
        result_summary=result_summary,
    )


# 将 AgentRun 标记为失败，并把错误信息写入运行记录和事件流。
def fail_agent_run(
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
    error: dict[str, Any],
) -> AgentRun | None:
    append_trace_event(
        project_id,
        conversation_id,
        agent_run_id,
        "agent_run_failed",
        "agent_run_records",
        {"error": error},
    )
    return AgentRunManager.fail_agent_run(
        project_id,
        conversation_id,
        agent_run_id,
        error,
    )


# 将 AgentRun 标记为取消，用于用户主动中断后台运行。
def cancel_agent_run(
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
) -> AgentRun | None:
    append_trace_event(
        project_id,
        conversation_id,
        agent_run_id,
        "agent_run_cancelled",
        "agent_run_records",
        {},
    )
    return AgentRunManager.update_agent_run(
        project_id,
        conversation_id,
        agent_run_id,
        {
            "lifecycle_status": "cancelled",
            "completed_at": _now(),
        },
    )


# 表示当前已有一个 AgentRun 正在运行，不能再启动新的后台运行。
class AgentRunConflictError(RuntimeError):
    # 保存冲突的 active_agent_run_id，方便 API 层返回给前端。
    def __init__(self, active_agent_run_id: str):
        super().__init__(f"another AgentRun is already active: {active_agent_run_id}")
        self.active_agent_run_id = active_agent_run_id


class AgentRunExecutionManager:
    """Run one background AgentRun and keep a replayable TraceEvent stream."""

    # 初始化后台运行控制器，并在需要时把上次进程遗留的运行标记为 orphaned。
    def __init__(self, recover_orphans: bool = True):
        self._lock = threading.RLock()
        self._run_locks: dict[str, threading.RLock] = {}
        self._conditions: dict[str, threading.Condition] = {}
        self._cancel_callbacks: dict[str, Callable[[], None]] = {}
        self._run_locations: dict[str, tuple[str, str]] = {}
        if recover_orphans:
            self.mark_orphaned_agent_runs()

    # 创建一条 AgentRun，启动后台线程，并立刻返回运行记录。
    def create_agent_run(
        self,
        project_id: str,
        conversation_id: str,
        message: str,
        runner: Runner,
        *,
        agent_run_id: str | None = None,
        simulation_case_id: str | None = None,
        workflow_step_id: str | None = None,
        trigger_type: str = "user_message",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            active = self.get_active_agent_run()
            if active:
                raise AgentRunConflictError(active["agent_run_id"])

            agent_run, _trace = start_agent_run(
                project_id,
                conversation_id,
                agent_run_id=agent_run_id,
                simulation_case_id=simulation_case_id,
                workflow_step_id=workflow_step_id,
                trigger_type=trigger_type,
                lifecycle_status="queued",
                metadata={
                    **(metadata or {}),
                    "message": message,
                },
            )
            self._remember_location(agent_run)
            self._condition(agent_run.agent_run_id)

        thread = threading.Thread(
            target=self._run_agent_run,
            args=(agent_run.agent_run_id, runner),
            daemon=True,
            name=f"wpagent-{agent_run.agent_run_id}",
        )
        thread.start()
        return agent_run_to_record(agent_run)

    # 在线程里真正执行 Agent，并根据执行结果更新 AgentRun 状态。
    def _run_agent_run(self, agent_run_id: str, runner: Runner) -> None:
        project_id, conversation_id = self._locate_agent_run(agent_run_id)
        self._set_status(project_id, conversation_id, agent_run_id, "running")
        self.append_event(
            agent_run_id,
            {"type": "agent_run_status", "data": {"status": "running"}},
        )

        # 把 runtime 产生的事件写入当前 AgentRun 的 TraceEvent。
        def emit(event: dict[str, Any]) -> None:
            self.append_event(agent_run_id, event)

        # 记录 runtime 提供的取消回调，用户取消时会调用它。
        def register_cancel(callback: Callable[[], None]) -> None:
            with self._lock:
                self._cancel_callbacks[agent_run_id] = callback

        try:
            runner_result = runner(emit, register_cancel)
            current = self.get_agent_run_record(agent_run_id) or {}
            requested_status = ""
            result_summary = ""
            if isinstance(runner_result, dict):
                requested_status = str(runner_result.get("status") or "")
                result_summary = str(runner_result.get("result_summary") or "")
            elif runner_result is not None:
                result_summary = str(runner_result)

            status = "completed"
            if current.get("status") == "cancelling" or requested_status == "cancelled":
                status = "cancelled"
            elif requested_status in {"failed", "orphaned"}:
                status = requested_status

            if status == "cancelled":
                cancel_agent_run(project_id, conversation_id, agent_run_id)
            elif status == "failed":
                fail_agent_run(
                    project_id,
                    conversation_id,
                    agent_run_id,
                    {"message": result_summary or "AgentRun failed."},
                )
            else:
                complete_agent_run(
                    project_id,
                    conversation_id,
                    agent_run_id,
                    result_summary=result_summary[:1000],
                )
            self.append_event(
                agent_run_id,
                {"type": "agent_run_status", "data": {"status": status}},
            )
        except Exception as exc:
            error = {"message": str(exc), "type": type(exc).__name__}
            self.append_event(agent_run_id, {"type": "error", "data": error})
            fail_agent_run(project_id, conversation_id, agent_run_id, error)
            self.append_event(
                agent_run_id,
                {"type": "agent_run_status", "data": {"status": "failed"}},
            )
        finally:
            with self._lock:
                self._cancel_callbacks.pop(agent_run_id, None)
            self._notify(agent_run_id)

    # 追加一条前端事件流事件，同时落盘为 TraceEvent。
    def append_event(self, agent_run_id: str, event: dict[str, Any]) -> dict[str, Any]:
        project_id, conversation_id = self._locate_agent_run(agent_run_id)
        lock = self._run_lock(agent_run_id)
        with lock:
            agent_run = AgentRunManager.get_agent_run(
                project_id,
                conversation_id,
                agent_run_id,
            )
            if agent_run is None:
                raise KeyError(agent_run_id)
            trace_event = append_trace_event(
                project_id,
                conversation_id,
                agent_run_id,
                str(event.get("type", "message")),
                "agent_run_execution",
                event.get("data", {}),
            )
        self._notify(agent_run_id)
        return _trace_event_to_stream_event(trace_event)

    # 读取指定 sequence 之后的事件，用于 SSE 断线重连。
    def events_since(
        self,
        agent_run_id: str,
        after_event_id: int = 0,
    ) -> list[dict[str, Any]]:
        project_id, conversation_id = self._locate_agent_run(agent_run_id)
        if AgentRunManager.get_agent_run(project_id, conversation_id, agent_run_id) is None:
            raise KeyError(agent_run_id)
        events = TraceManager.read_events(project_id, conversation_id, agent_run_id)
        return [
            _trace_event_to_stream_event(event)
            for event in events
            if event.sequence > after_event_id
        ]

    # 等待某个 AgentRun 产生新事件，主要给 SSE 循环减少空转使用。
    def wait(self, agent_run_id: str, timeout: float = 1.0) -> None:
        condition = self._condition(agent_run_id)
        with condition:
            condition.wait(timeout=timeout)

    # 请求取消一个正在运行的 AgentRun，并调用 runtime 注册的取消回调。
    def cancel(self, agent_run_id: str) -> dict[str, Any]:
        project_id, conversation_id = self._locate_agent_run(agent_run_id)
        agent_run = AgentRunManager.get_agent_run(
            project_id,
            conversation_id,
            agent_run_id,
        )
        if agent_run is None:
            raise KeyError(agent_run_id)
        if agent_run.lifecycle_status in TERMINAL_STATUSES:
            return agent_run_to_record(agent_run)

        self._set_status(project_id, conversation_id, agent_run_id, "cancelling")
        self.append_event(
            agent_run_id,
            {"type": "agent_run_status", "data": {"status": "cancelling"}},
        )
        with self._lock:
            callback = self._cancel_callbacks.get(agent_run_id)
        if callback:
            callback()
        current = AgentRunManager.get_agent_run(
            project_id,
            conversation_id,
            agent_run_id,
        )
        if current is None:
            raise KeyError(agent_run_id)
        return agent_run_to_record(current)

    # 读取一个 AgentRun，并转成运行控制层使用的字典。
    def get_agent_run_record(self, agent_run_id: str) -> dict[str, Any] | None:
        try:
            project_id, conversation_id = self._locate_agent_run(agent_run_id)
        except KeyError:
            return None
        agent_run = AgentRunManager.get_agent_run(
            project_id,
            conversation_id,
            agent_run_id,
        )
        if agent_run is None:
            return None
        return agent_run_to_record(agent_run)

    # 查找当前仍在运行或排队的 AgentRun，全局只允许一个。
    def get_active_agent_run(self) -> dict[str, Any] | None:
        records: list[dict[str, Any]] = []
        for agent_run in self._iter_agent_runs():
            if agent_run.lifecycle_status in ACTIVE_STATUSES:
                self._remember_location(agent_run)
                records.append(agent_run_to_record(agent_run))
        records.sort(key=lambda item: item.get("created_at", ""), reverse=True)
        return records[0] if records else None

    # 把进程重启前遗留的 active AgentRun 标记为 orphaned。
    def mark_orphaned_agent_runs(self) -> None:
        for agent_run in self._iter_agent_runs():
            if agent_run.lifecycle_status not in ACTIVE_STATUSES:
                continue
            AgentRunManager.update_agent_run(
                agent_run.project_id,
                agent_run.conversation_id,
                agent_run.agent_run_id,
                {
                    "lifecycle_status": "orphaned",
                    "error": {
                        "message": "后端进程已重启，Agent 运行线程无法恢复；远程软件运行可能仍在继续。"
                    },
                    "completed_at": _now(),
                },
            )

    # 更新 AgentRun 状态，并唤醒等待事件的 SSE 循环。
    def _set_status(
        self,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
        status: str,
    ) -> None:
        updates: dict[str, Any] = {"lifecycle_status": status}
        if status == "running":
            updates["started_at"] = _now()
        if status in TERMINAL_STATUSES:
            updates["completed_at"] = _now()
        AgentRunManager.update_agent_run(
            project_id,
            conversation_id,
            agent_run_id,
            updates,
        )
        self._notify(agent_run_id)

    # 记住 agent_run_id 属于哪个 project 和 conversation，避免频繁全盘查找。
    def _remember_location(self, agent_run: AgentRun) -> None:
        self._run_locations[agent_run.agent_run_id] = (
            agent_run.project_id,
            agent_run.conversation_id,
        )

    # 根据 agent_run_id 找到它所属的 project_id 和 conversation_id。
    def _locate_agent_run(self, agent_run_id: str) -> tuple[str, str]:
        with self._lock:
            cached = self._run_locations.get(agent_run_id)
        if cached:
            return cached

        for agent_run in self._iter_agent_runs():
            if agent_run.agent_run_id == agent_run_id:
                self._remember_location(agent_run)
                return agent_run.project_id, agent_run.conversation_id
        raise KeyError(agent_run_id)

    # 遍历磁盘上所有 AgentRun，用于恢复、查找和全局 active 检查。
    def _iter_agent_runs(self) -> list[AgentRun]:
        runs: list[AgentRun] = []
        for project_id in ProjectManager.list_projects():
            for conversation_id in ConversationManager.list_conversations(project_id):
                for agent_run_id in AgentRunManager.list_agent_runs(
                    project_id,
                    conversation_id,
                ):
                    agent_run = AgentRunManager.get_agent_run(
                        project_id,
                        conversation_id,
                        agent_run_id,
                    )
                    if agent_run is not None:
                        runs.append(agent_run)
        return runs

    # 获取某个 AgentRun 专属的锁，避免同一运行的事件并发写入时乱序。
    def _run_lock(self, agent_run_id: str) -> threading.RLock:
        with self._lock:
            return self._run_locks.setdefault(agent_run_id, threading.RLock())

    # 获取某个 AgentRun 专属的条件变量，供 SSE 等待新事件。
    def _condition(self, agent_run_id: str) -> threading.Condition:
        with self._lock:
            return self._conditions.setdefault(agent_run_id, threading.Condition())

    # 唤醒等待这个 AgentRun 新事件的线程。
    def _notify(self, agent_run_id: str) -> None:
        condition = self._condition(agent_run_id)
        with condition:
            condition.notify_all()
