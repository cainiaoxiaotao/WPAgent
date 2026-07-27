"""AgentRun 后台执行、取消和事件重放测试。"""

from __future__ import annotations

import threading
import time

import pytest

from agent.records.agent_run_records import (
    AgentRunConflictError,
    AgentRunExecutionManager,
)
from app.common.conversation import ConversationManager
from app.common.project import ProjectManager
from app.common.state import StateManager


# 创建 AgentRun 测试所需的 Project 和 Conversation。
def _prepare_scope(tmp_path, monkeypatch) -> tuple[str, str]:
    monkeypatch.setattr(StateManager, "_projects_root", tmp_path / "projects")
    ProjectManager.create_project("project_agent_run")
    ConversationManager.create_conversation(
        "project_agent_run", "conversation_agent_run"
    )
    return "project_agent_run", "conversation_agent_run"


# 等待后台 AgentRun 到达指定状态。
def _wait_for_status(manager, agent_run_id, statuses, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        agent_run = manager.get_agent_run_record(agent_run_id)
        if agent_run and agent_run["status"] in statuses:
            return agent_run
        time.sleep(0.01)
    raise AssertionError(f"AgentRun 未进入状态: {statuses}")


# 等待指定 TraceEvent 出现，避免后台线程时序导致测试偶发失败。
def _wait_for_event(manager, agent_run_id, event_type, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        events = manager.events_since(agent_run_id, 0)
        if any(event["type"] == event_type for event in events):
            return events
        time.sleep(0.01)
    raise AssertionError(f"AgentRun 未产生事件: {event_type}")


# 等待 AgentRun 状态事件写入 Trace，状态记录和事件写入不是同一个磁盘操作。
def _wait_for_status_event(manager, agent_run_id, status, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        events = manager.events_since(agent_run_id, 0)
        if any(
            event["type"] == "agent_run_status"
            and event["data"].get("status") == status
            for event in events
        ):
            return events
        time.sleep(0.01)
    raise AssertionError(f"AgentRun 未产生状态事件: {status}")


# 验证 SSE 断开后仍能按事件序号重放 TraceEvent。
def test_agent_run_events_can_be_replayed(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    manager = AgentRunExecutionManager(recover_orphans=False)
    release = threading.Event()

    def runner(emit, register_cancel):
        emit({"type": "thinking", "data": {"text": "one"}})
        release.wait(timeout=1)
        emit({"type": "response", "data": {"text": "done"}})

    created = manager.create_agent_run(
        project_id, conversation_id, "test", runner
    )
    agent_run_id = created["agent_run_id"]
    _wait_for_status(manager, agent_run_id, {"running"})
    first = _wait_for_event(manager, agent_run_id, "thinking")
    cursor = first[-1]["event_id"]

    release.set()
    _wait_for_status(manager, agent_run_id, {"completed"})
    _wait_for_status_event(manager, agent_run_id, "completed")
    replay = manager.events_since(agent_run_id, cursor)
    assert any(event["type"] == "response" for event in replay)
    assert any(
        event["type"] == "agent_run_status"
        and event["data"].get("status") == "completed"
        for event in replay
    )


# 验证用户取消会调用 Runtime 注册的中断回调。
def test_agent_run_cancel_invokes_callback(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    manager = AgentRunExecutionManager(recover_orphans=False)
    cancelled = threading.Event()

    def runner(emit, register_cancel):
        register_cancel(cancelled.set)
        cancelled.wait(timeout=1)

    created = manager.create_agent_run(
        project_id, conversation_id, "test", runner
    )
    agent_run_id = created["agent_run_id"]
    _wait_for_status(manager, agent_run_id, {"running"})
    manager.cancel(agent_run_id)
    assert cancelled.wait(timeout=1)
    assert _wait_for_status(manager, agent_run_id, {"cancelled"})["status"] == "cancelled"


# 验证全局只允许一个活动 AgentRun，避免同一 Agent 并发污染上下文。
def test_only_one_agent_run_can_be_active(tmp_path, monkeypatch):
    project_id, conversation_id = _prepare_scope(tmp_path, monkeypatch)
    manager = AgentRunExecutionManager(recover_orphans=False)
    release = threading.Event()

    def runner(emit, register_cancel):
        release.wait(timeout=1)

    first = manager.create_agent_run(
        project_id, conversation_id, "one", runner
    )
    _wait_for_status(manager, first["agent_run_id"], {"running"})
    with pytest.raises(AgentRunConflictError):
        manager.create_agent_run(project_id, conversation_id, "two", runner)
    release.set()
    _wait_for_status(manager, first["agent_run_id"], {"completed"})
