"""Health API route."""

from __future__ import annotations

from fastapi import APIRouter

from agent.api import dependencies


router = APIRouter(prefix="/api", tags=["health"])


# 返回服务健康状态和当前活跃 AgentRun。
@router.get("/health")
async def health():
    active_agent_run = dependencies.agent_run_manager.get_active_agent_run()
    return {
        "status": "ok",
        "agent_ready": dependencies.agent is not None,
        "active_agent_run_id": (
            active_agent_run.get("agent_run_id") if active_agent_run else None
        ),
    }
