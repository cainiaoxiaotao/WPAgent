"""AgentRun API routes."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from agent.api.dependencies import agent_run_manager
from agent.api.utils import today, validate_id
from agent.records.agent_run_records import AgentRunConflictError, TERMINAL_STATUSES
from agent.services.agent_run_service import create_agent_run as start_agent_run
from app.common.state import StateManager


router = APIRouter(prefix="/api/agent-runs", tags=["agent-runs"])


# 校验创建 AgentRun 所需的 project_id 和 conversation_id。
def _validate_agent_run_scope(project_id: str, conversation_id: str) -> tuple[str, str]:
    resolved_project_id = project_id.strip()
    resolved_conversation_id = conversation_id.strip()
    if not resolved_project_id:
        raise HTTPException(status_code=400, detail="project_id 不能为空")
    if not resolved_conversation_id:
        raise HTTPException(status_code=400, detail="conversation_id 不能为空")
    validate_id(resolved_project_id, "项目 ID")
    validate_id(resolved_conversation_id, "Conversation ID")
    return resolved_project_id, resolved_conversation_id


# 为 AgentRun 提供 SSE 事件流，支持通过 after 参数断线续传。
async def _agent_run_sse_generator(
    agent_run_id: str,
    after: int,
    request: Request,
):
    cursor = max(after, 0)
    while True:
        if await request.is_disconnected():
            break
        events = agent_run_manager.events_since(agent_run_id, cursor)
        for event in events:
            cursor = event["event_id"]
            yield (
                f"id: {cursor}\n"
                f"event: {event['type']}\n"
                f"data: {json.dumps(event['data'], ensure_ascii=False)}\n\n"
            )
        agent_run = agent_run_manager.get_agent_run_record(agent_run_id)
        if not agent_run:
            break
        if (
            agent_run["status"] in TERMINAL_STATUSES
            and cursor >= agent_run.get("last_event_id", 0)
        ):
            break
        if not events:
            yield ": keepalive\n\n"
            await asyncio.sleep(0.5)


# 创建后台 AgentRun，返回 agent_run_id。
@router.post("")
async def create_agent_run(request: Request):
    body = await request.json()
    user_input = str(body.get("message", "")).strip()
    if not user_input:
        raise HTTPException(status_code=400, detail="消息不能为空")
    project_id = str(body.get("project_id", ""))
    conversation_id = str(body.get("conversation_id", ""))
    resolved_project_id, resolved_conversation_id = _validate_agent_run_scope(
        project_id,
        conversation_id,
    )
    try:
        agent_run = start_agent_run(
            user_input,
            resolved_project_id,
            resolved_conversation_id,
            project_title=body.get("project_title") or f"Project {today()}",
            conversation_title=(
                body.get("conversation_title") or f"Conversation {today()}"
            ),
        )
    except AgentRunConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "已有 AgentRun 正在运行",
                "active_agent_run_id": exc.active_agent_run_id,
            },
        )
    return {"agent_run": agent_run}


# 查询 AgentRun 状态。
@router.get("/{agent_run_id}")
async def get_agent_run(agent_run_id: str):
    validate_id(agent_run_id, "AgentRun ID")
    agent_run = agent_run_manager.get_agent_run_record(agent_run_id)
    if not agent_run:
        raise HTTPException(status_code=404, detail="AgentRun 不存在")
    return {"agent_run": agent_run}


# 读取当前 AgentRun 的 readable.log，供前端原样显示终端日志。
@router.get("/{agent_run_id}/readable-log")
async def get_agent_run_readable_log(agent_run_id: str, offset: int = 0):
    validate_id(agent_run_id, "AgentRun ID")
    agent_run = agent_run_manager.get_agent_run_record(agent_run_id)
    if not agent_run:
        raise HTTPException(status_code=404, detail="AgentRun 不存在")

    log_path = StateManager._resolve(
        agent_run["project_id"],
        "conversations",
        agent_run["conversation_id"],
        "agent_runs",
        agent_run_id,
        "readable.log",
    )
    if not log_path.exists():
        return {"content": "", "size": 0}

    size = log_path.stat().st_size
    safe_offset = min(max(offset, 0), size)
    with open(log_path, "rb") as f:
        f.seek(safe_offset)
        content = f.read().decode("utf-8", errors="replace")
    return {"content": content, "size": size}


# AgentRun SSE 事件流订阅，支持 after 断线重连。
@router.get("/{agent_run_id}/events")
async def stream_agent_run_events(
    agent_run_id: str,
    request: Request,
    after: int = 0,
):
    validate_id(agent_run_id, "AgentRun ID")
    if not agent_run_manager.get_agent_run_record(agent_run_id):
        raise HTTPException(status_code=404, detail="AgentRun 不存在")
    return StreamingResponse(
        _agent_run_sse_generator(agent_run_id, after, request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# 取消正在运行的 AgentRun。
@router.post("/{agent_run_id}/cancel")
async def cancel_agent_run(agent_run_id: str):
    validate_id(agent_run_id, "AgentRun ID")
    try:
        agent_run = agent_run_manager.cancel(agent_run_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="AgentRun 不存在")
    return {"agent_run": agent_run}
