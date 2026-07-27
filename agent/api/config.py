"""Configuration API routes."""

from __future__ import annotations

from fastapi import APIRouter, Request

from agent.api.dependencies import ROOT, load_config, save_config
from agent.api.utils import deep_merge


router = APIRouter(prefix="/api/config", tags=["config"])


# 读取当前用户配置。
@router.get("")
async def get_config():
    config = load_config()
    config_path = ROOT / "config" / "user_config.yaml"
    return {
        "config": config,
        "path": str(config_path),
    }


# 更新用户配置，只覆盖请求体提供的字段。
@router.put("")
async def put_config(request: Request):
    body = await request.json()
    current = load_config()
    merged = deep_merge(current, body)
    save_config(merged)
    return {"status": "ok"}
