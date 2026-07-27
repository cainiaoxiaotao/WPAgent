"""Artifact 元数据与不可变内容 API。"""

from __future__ import annotations

import mimetypes

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from agent.api.utils import validate_id
from agent.services import artifact_service


router = APIRouter(prefix="/api", tags=["artifacts"])


# 读取一个 Artifact 的登记信息和稳定内容 URL。
@router.get(
    "/projects/{project_id}/conversations/{conversation_id}/simulation-cases/"
    "{simulation_case_id}/artifacts/{artifact_id}"
)
async def get_artifact(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    artifact_id: str,
):
    for value, label in (
        (project_id, "Project ID"),
        (conversation_id, "Conversation ID"),
        (simulation_case_id, "SimulationCase ID"),
        (artifact_id, "Artifact ID"),
    ):
        validate_id(value, label)
    try:
        artifact = artifact_service.get_artifact_payload(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Artifact 不存在")
    return {"artifact": artifact}


# 按 Artifact 清单返回确切文件，URL 中的 Artifact ID 保证版本不会被覆盖。
@router.get(
    "/projects/{project_id}/conversations/{conversation_id}/simulation-cases/"
    "{simulation_case_id}/artifacts/{artifact_id}/content"
)
async def get_artifact_content(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    artifact_id: str,
    location_index: int = Query(default=0, ge=0),
    file: str = Query(default=""),
):
    for value, label in (
        (project_id, "Project ID"),
        (conversation_id, "Conversation ID"),
        (simulation_case_id, "SimulationCase ID"),
        (artifact_id, "Artifact ID"),
    ):
        validate_id(value, label)
    try:
        _, path, expected_hash = artifact_service.resolve_artifact_file(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
            location_index=location_index,
            relative_path=file,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Artifact 不存在")
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Artifact 文件不存在")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    headers = {
        "Cache-Control": "public, max-age=31536000, immutable",
        "X-Content-Type-Options": "nosniff",
    }
    if expected_hash:
        headers["ETag"] = f'"{expected_hash}"'
    return FileResponse(
        path,
        media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
        headers=headers,
    )
