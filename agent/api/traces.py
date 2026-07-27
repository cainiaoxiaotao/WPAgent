"""Trace and evolution API routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from agent.api.utils import validate_id
from agent.services import evolution_service, trace_service


router = APIRouter(prefix="/api", tags=["traces"])


# 列出指定 Conversation 下的 AgentRun。
@router.get("/projects/{project_id}/conversations/{conversation_id}/agent-runs")
async def list_agent_runs(project_id: str, conversation_id: str):
    validate_id(project_id, "项目 ID")
    validate_id(conversation_id, "Conversation ID")
    return {"agent_runs": trace_service.list_agent_runs(project_id, conversation_id)}


# 读取新生命周期中的 Trace 索引和事件流。
@router.get(
    "/projects/{project_id}/conversations/{conversation_id}/agent-runs/{agent_run_id}/trace"
)
async def get_agent_run_trace(project_id: str, conversation_id: str, agent_run_id: str):
    validate_id(project_id, "项目 ID")
    validate_id(conversation_id, "Conversation ID")
    validate_id(agent_run_id, "AgentRun ID")
    try:
        return trace_service.get_agent_run_trace(
            project_id,
            conversation_id,
            agent_run_id,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Trace 不存在")


# 列出 Evolution Candidates 或 Skills。
@router.get("/evolution")
async def list_evolution(type: str = "candidates", status: str = ""):
    return evolution_service.list_evolution(resource_type=type, status=status)


# 手动重跑新生命周期 Trace 的候选经验提炼。
@router.post(
    "/projects/{project_id}/conversations/{conversation_id}/agent-runs/{agent_run_id}/distill"
)
async def distill_evolution_trace(
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
):
    validate_id(project_id, "项目 ID")
    validate_id(conversation_id, "Conversation ID")
    validate_id(agent_run_id, "AgentRun ID")
    return evolution_service.distill_evolution_trace(
        project_id,
        conversation_id,
        agent_run_id,
    )


# 通用 Evolution 操作，包括评测、发布、拒绝和回滚。
@router.post("/evolution/action")
async def evolution_action(request: Request):
    body = await request.json()
    resource = body.get("resource")
    resource_id = body.get("id", "")

    validate_id(resource_id, f"{resource} ID")
    try:
        return evolution_service.evolution_action(body)
    except KeyError:
        raise HTTPException(status_code=404, detail="资源不存在")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
