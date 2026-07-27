"""Project, Conversation, and Message API routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from agent.api.utils import validate_id
from agent.services import conversation_service


router = APIRouter(prefix="/api", tags=["lifecycle"])


# 列出所有 Project。
@router.get("/projects")
async def list_projects():
    return {"projects": conversation_service.list_projects()}


# 创建或获取一个 Project。
@router.post("/projects")
async def create_project(request: Request):
    body = await request.json()
    project_id = str(body.get("project_id", "")).strip()
    if not project_id:
        raise HTTPException(status_code=400, detail="project_id 不能为空")
    validate_id(project_id, "项目 ID")
    try:
        project = conversation_service.create_project(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"project": project}


# 读取一个 Project。
@router.get("/projects/{project_id}")
async def get_project(project_id: str):
    validate_id(project_id, "项目 ID")
    try:
        project = conversation_service.get_project(project_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Project 不存在")
    return {"project": project}


# 更新一个 Project 的元数据。
@router.put("/projects/{project_id}")
async def update_project(project_id: str, request: Request):
    validate_id(project_id, "项目 ID")
    body = await request.json()
    try:
        project = conversation_service.update_project(project_id, body)
    except KeyError:
        raise HTTPException(status_code=404, detail="Project 不存在")
    return {"project": project}


# 列出 Project 下的所有 Conversation。
@router.get("/projects/{project_id}/conversations")
async def list_conversations(project_id: str):
    validate_id(project_id, "项目 ID")
    try:
        conversations = conversation_service.list_conversations(project_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Project 不存在")
    return {"conversations": conversations}


# 创建或获取一个 Conversation。
@router.post("/projects/{project_id}/conversations")
async def create_conversation(project_id: str, request: Request):
    validate_id(project_id, "项目 ID")
    body = await request.json()
    conversation_id = str(body.get("conversation_id", "")).strip()
    if not conversation_id:
        raise HTTPException(status_code=400, detail="conversation_id 不能为空")
    validate_id(conversation_id, "Conversation ID")
    try:
        conversation = conversation_service.create_conversation(project_id, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"conversation": conversation}


# 读取一个 Conversation。
@router.get("/projects/{project_id}/conversations/{conversation_id}")
async def get_conversation(project_id: str, conversation_id: str):
    validate_id(project_id, "项目 ID")
    validate_id(conversation_id, "Conversation ID")
    try:
        conversation = conversation_service.get_conversation(
            project_id,
            conversation_id,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Conversation 不存在")
    return {"conversation": conversation}


# 更新一个 Conversation 的元数据。
@router.put("/projects/{project_id}/conversations/{conversation_id}")
async def update_conversation(project_id: str, conversation_id: str, request: Request):
    validate_id(project_id, "项目 ID")
    validate_id(conversation_id, "Conversation ID")
    body = await request.json()
    try:
        conversation = conversation_service.update_conversation(
            project_id,
            conversation_id,
            body,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Conversation 不存在")
    return {"conversation": conversation}


# 永久删除一个 Conversation 及其全部持久化内容。
@router.delete("/projects/{project_id}/conversations/{conversation_id}")
async def delete_conversation(project_id: str, conversation_id: str):
    validate_id(project_id, "项目 ID")
    validate_id(conversation_id, "Conversation ID")
    try:
        conversation_service.delete_conversation(project_id, conversation_id)
    except conversation_service.ConversationBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except KeyError:
        raise HTTPException(status_code=404, detail="Conversation 不存在")
    return {"deleted": True, "conversation_id": conversation_id}


# 读取一个 Conversation 下的所有消息。
@router.get("/projects/{project_id}/conversations/{conversation_id}/messages")
async def list_messages(project_id: str, conversation_id: str):
    validate_id(project_id, "项目 ID")
    validate_id(conversation_id, "Conversation ID")
    return {
        "messages": conversation_service.list_messages(project_id, conversation_id)
    }


# 向 Conversation 追加一条消息，主要供前端或调试入口使用。
@router.post("/projects/{project_id}/conversations/{conversation_id}/messages")
async def append_message(project_id: str, conversation_id: str, request: Request):
    validate_id(project_id, "项目 ID")
    validate_id(conversation_id, "Conversation ID")
    body = await request.json()
    try:
        message = conversation_service.append_message(
            project_id,
            conversation_id,
            body,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"message": message}
