"""PDF 文本提取 — 基于 PyMuPDF (fitz)。"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def extract_pdf(path: str | Path, max_chars: int = 100_000) -> dict:
    """提取 PDF 文本内容。

    Returns:
        {"status": "succeeded", "title": ..., "content": ..., "pages": ...}
        或 {"status": "failed", "error": ...}
    """
    path = Path(path)
    if not path.exists():
        return {"status": "failed", "error": f"文件不存在: {path}"}
    if path.suffix.lower() != ".pdf":
        return {"status": "failed", "error": f"非 PDF 文件: {path.name}"}

    try:
        import fitz  # PyMuPDF
    except ImportError:
        return {"status": "failed", "error": "PyMuPDF 未安装: pip install PyMuPDF"}

    try:
        doc = fitz.open(str(path))
    except Exception as e:
        return {"status": "failed", "error": f"无法打开 PDF: {e}"}

    pages_text: list[str] = []
    total_chars = 0
    for page_num, page in enumerate(doc, 1):
        text = page.get_text()
        if total_chars + len(text) > max_chars:
            allowed = max_chars - total_chars
            if allowed > 0:
                pages_text.append(text[:allowed])
            pages_text.append(f"\n\n[截断: 超过 {max_chars} 字符限制]")
            total_chars = max_chars
            break
        pages_text.append(text)
        total_chars += len(text)

    title = Path(doc.metadata.get("title", "")).stem if doc.metadata.get("title") else path.stem
    author = doc.metadata.get("author", "")
    page_count = len(doc)
    doc.close()

    content = "\n".join(pages_text).strip()
    if not content:
        # PDF 可能是扫描件/纯图片
        content = f"[警告: 此 PDF 未提取到文本内容（{page_count} 页），可能为扫描件。]"

    return {
        "status": "succeeded",
        "title": title,
        "author": author,
        "pages": page_count,
        "content": content,
        "content_length": len(content),
        "truncated": total_chars >= max_chars,
    }
