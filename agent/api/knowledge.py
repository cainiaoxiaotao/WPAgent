"""Knowledge ingestion API routes."""

from __future__ import annotations

import logging

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from agent.services import knowledge_service


router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])
log = logging.getLogger("server.knowledge")


# 从 URL 或文本摄取知识。
@router.post("/ingest")
async def ingest_knowledge(body: dict):
    try:
        return knowledge_service.ingest_knowledge(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        log.exception("知识摄取失败")
        raise HTTPException(status_code=500, detail=str(exc))


# 上传文件并摄取知识。
@router.post("/upload")
async def upload_knowledge(
    file: UploadFile = File(...),
    title: str = Form(""),
    category: str = Form(""),
    tags: str = Form(""),
    author: str = Form("user"),
):
    try:
        return await knowledge_service.upload_knowledge(
            file,
            title=title,
            category=category,
            tags=tags,
            author=author,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        log.exception("文件上传摄取失败")
        raise HTTPException(status_code=500, detail=str(exc))


# 列出用户导入的知识。
@router.get("/user")
async def list_user_knowledge(category: str = ""):
    return knowledge_service.list_user_knowledge(category=category)


# 删除用户导入的知识。
@router.delete("/user/{filename:path}")
async def delete_user_knowledge(filename: str):
    try:
        return knowledge_service.delete_user_knowledge(filename)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
