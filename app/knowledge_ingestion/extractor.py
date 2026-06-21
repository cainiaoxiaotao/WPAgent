"""知识摄取入口 — 统一接收、分类、格式化、存储。

支持来源:
  - source_type="url":   传入 url，自动抓取
  - source_type="file":  传入 file_path，自动识别格式
  - source_type="text":  传入 raw_text，直接处理
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from app.knowledge_ingestion.classifier import classify_content, suggest_tags
from app.knowledge_ingestion.formatter import clean_content
from app.knowledge_ingestion.storage import save_knowledge

logger = logging.getLogger(__name__)

MAX_CONTENT_CHARS = 100_000


@dataclass
class IngestRequest:
    """知识摄取请求。"""
    source_type: str  # "url" | "file" | "text"
    source_value: str  # URL / 文件路径 / 原始文本
    title: str = ""
    category: str = ""
    tags: list[str] | None = None
    author: str = "user"


@dataclass
class IngestResult:
    """知识摄取结果。"""
    status: str  # "succeeded" | "failed" | "preview"
    title: str = ""
    content: str = ""
    category: str = ""
    tags: list[str] | None = None
    suggested_category: str = ""
    suggested_tags: list[str] | None = None
    store_result: dict | None = None
    error: str = ""
    preview: dict | None = None


def ingest(request: IngestRequest, preview: bool = False) -> IngestResult:
    """摄取知识 — 提取 → 分类 → 格式化 → 存储。

    Args:
        request: 摄取请求
        preview: True 则只返回提取结果不写入

    Returns:
        IngestResult
    """
    # 1. 提取
    extracted = _extract_source(request)
    if extracted["status"] == "failed":
        return IngestResult(status="failed", error=extracted.get("error", "提取失败"))

    title = request.title or extracted.get("title", "")
    content = clean_content(extracted.get("content", ""))

    if not content or len(content) < 10:
        return IngestResult(status="failed", error="提取内容为空或过短")

    # 2. 分类
    suggested_cat = request.category or classify_content(
        content, title=title, filename=extracted.get("source_file", ""),
    )
    suggested_tags_list = request.tags or suggest_tags(content, title=title)

    if preview:
        return IngestResult(
            status="preview",
            title=title,
            content=content[:5000],  # 预览只返回前 5000 字符
            category=request.category or suggested_cat,
            suggested_category=suggested_cat,
            suggested_tags=suggested_tags_list,
            preview={
                "content_length": len(content),
                "total_chars": len(content),
            },
        )

    # 3. 存储
    store_result = save_knowledge(
        title=title,
        content=content,
        category=suggested_cat,
        source_url=extracted.get("source_url", ""),
        source_file=extracted.get("source_file", ""),
        source_type=request.source_type,
        author=request.author,
        tags=suggested_tags_list,
    )

    return IngestResult(
        status="succeeded",
        title=title,
        content=content[:500],  # 返回摘要
        category=suggested_cat,
        tags=suggested_tags_list,
        store_result=store_result,
    )


def _extract_source(request: IngestRequest) -> dict:
    """根据来源类型提取内容。"""
    if request.source_type == "url":
        from app.knowledge_ingestion.url_ingestor import ingest_url
        return ingest_url(request.source_value, max_chars=MAX_CONTENT_CHARS)

    elif request.source_type == "file":
        path = Path(request.source_value)
        ext = path.suffix.lower()
        from app.knowledge_ingestion.pdf_extractor import extract_pdf
        from app.knowledge_ingestion.office_extractor import extract_office

        if ext == ".pdf":
            result = extract_pdf(path, max_chars=MAX_CONTENT_CHARS)
            result["source_file"] = path.name
            return result
        elif ext in (".docx", ".pptx", ".md", ".txt", ".markdown", ".xlsx"):
            result = extract_office(path, max_chars=MAX_CONTENT_CHARS)
            result["source_file"] = path.name
            return result
        else:
            # 尝试 office extractor 兜底
            result = extract_office(path, max_chars=MAX_CONTENT_CHARS)
            result["source_file"] = path.name
            return result

    elif request.source_type == "text":
        return {
            "status": "succeeded",
            "title": request.title or "用户输入",
            "content": request.source_value,
        }

    return {"status": "failed", "error": f"未知来源类型: {request.source_type}"}
