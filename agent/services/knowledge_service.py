"""Knowledge ingestion business service."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import UploadFile


ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".docx", ".pptx", ".md", ".txt", ".markdown", ".xlsx"}
MAX_UPLOAD_SIZE = 50 * 1024 * 1024


# 将摄取结果转换成 API 可返回的字典。
def _ingest_result_to_dict(result, *, include_content: bool = False) -> dict[str, Any]:
    if result.status == "failed":
        return {"status": "failed", "error": result.error}
    payload = {
        "status": result.status,
        "title": result.title,
        "category": result.category,
        "tags": result.tags,
        "store_result": result.store_result,
    }
    if include_content:
        payload.update({
            "suggested_category": result.suggested_category,
            "suggested_tags": result.suggested_tags,
            "content": result.content,
            "preview": result.preview,
        })
    return payload


# 从 URL 或纯文本摄取知识。
def ingest_knowledge(body: dict[str, Any]) -> dict[str, Any]:
    source_type = body.get("source_type", "")
    source_value = body.get("source_value", "")
    if not source_type or not source_value:
        raise ValueError("source_type 和 source_value 必填")

    from app.knowledge_ingestion import IngestRequest, ingest

    request = IngestRequest(
        source_type=source_type,
        source_value=source_value,
        title=body.get("title", ""),
        category=body.get("category", ""),
        tags=body.get("tags"),
        author=body.get("author", "user"),
    )
    result = ingest(request, preview=body.get("preview", False))
    return _ingest_result_to_dict(result, include_content=True)


# 校验上传文件的大小和扩展名。
def validate_upload_file(file: UploadFile) -> str:
    if file.size and file.size > MAX_UPLOAD_SIZE:
        raise ValueError("文件超过大小限制 (50MB)")
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_UPLOAD_EXTENSIONS))
        raise ValueError(f"不支持的文件格式: {ext}，支持: {allowed}")
    return ext


# 上传文件并摄取知识。
async def upload_knowledge(
    file: UploadFile,
    *,
    title: str = "",
    category: str = "",
    tags: str = "",
    author: str = "user",
) -> dict[str, Any]:
    import shutil
    import tempfile

    ext = validate_upload_file(file)
    tmp_dir = Path(tempfile.mkdtemp(prefix="wpagent_upload_"))
    tmp_path = tmp_dir / f"upload{ext}"
    try:
        content = await file.read()
        tmp_path.write_bytes(content)

        from app.knowledge_ingestion import IngestRequest, ingest

        tag_list = [item.strip() for item in tags.split(",") if item.strip()] if tags else None
        request = IngestRequest(
            source_type="file",
            source_value=str(tmp_path),
            title=title,
            category=category,
            tags=tag_list,
            author=author,
        )
        result = ingest(request)
        return _ingest_result_to_dict(result)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# 列出用户导入的知识。
def list_user_knowledge(category: str = "") -> dict[str, Any]:
    from app.knowledge_ingestion.storage import list_user_knowledge as _list

    items = _list(category=category)
    return {"total": len(items), "items": items}


# 删除用户导入的知识。
def delete_user_knowledge(filename: str) -> dict[str, Any]:
    from app.knowledge_ingestion.storage import delete_user_knowledge as _delete

    result = _delete(filename)
    if result["status"] == "failed":
        raise FileNotFoundError(result["error"])
    return result
