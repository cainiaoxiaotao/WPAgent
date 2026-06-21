"""Office 文档文本提取 — 支持 DOCX, PPTX, 纯文本。

格式支持:
  - .docx → python-docx
  - .pptx → python-pptx
  - .md / .txt → 直接读取
  - .doc / .ppt → 提示需转换
  - .xlsx → openpyxl（基本支持）
"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

_SUPPORTED = {".docx", ".pptx", ".md", ".txt", ".markdown", ".xlsx"}


def extract_office(path: str | Path, max_chars: int = 100_000) -> dict:
    """提取 Office 文档文本内容。

    Returns:
        {"status": "succeeded", "title": ..., "content": ..., ...}
        或 {"status": "failed", "error": ...}
        或 {"status": "unsupported", "error": ..., "hint": ...}
    """
    path = Path(path)
    if not path.exists():
        return {"status": "failed", "error": f"文件不存在: {path}"}

    ext = path.suffix.lower()
    if ext not in _SUPPORTED and ext not in (".doc", ".ppt"):
        return {"status": "unsupported", "error": f"不支持的文件格式: {ext}"}

    title = path.stem

    try:
        if ext == ".docx":
            return _extract_docx(path, title, max_chars)
        elif ext == ".pptx":
            return _extract_pptx(path, title, max_chars)
        elif ext == ".xlsx":
            return _extract_xlsx(path, title, max_chars)
        elif ext in (".md", ".markdown", ".txt"):
            return _extract_text(path, title, max_chars)
        elif ext in (".doc", ".ppt"):
            return {
                "status": "unsupported",
                "error": f"旧版 {ext.upper()} 格式需要先转换为新版格式",
                "hint": f"请用 LibreOffice 转换: libreoffice --convert-to {ext}x \"{path}\"",
                "title": title,
            }
    except ImportError as e:
        return {"status": "failed", "error": f"缺少依赖库: {e}"}
    except Exception as e:
        logger.warning("提取 %s 失败: %s", path, e)
        return {"status": "failed", "error": f"提取失败: {e}"}

    return {"status": "failed", "error": f"未知后缀: {ext}"}


def _extract_docx(path: Path, title: str, max_chars: int) -> dict:
    """提取 .docx 文本。"""
    from docx import Document

    doc = Document(str(path))
    paragraphs: list[str] = []
    total = 0

    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        if total + len(text) + 1 > max_chars:
            allowed = max_chars - total
            if allowed > 0:
                paragraphs.append(text[:allowed])
            paragraphs.append("[截断]")
            total = max_chars
            break
        paragraphs.append(text)
        total += len(text) + 1

    # 表格
    for table in doc.tables:
        if total >= max_chars:
            break
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            line = " | ".join(cells)
            if total + len(line) + 1 > max_chars:
                break
            paragraphs.append(line)
            total += len(line) + 1

    content = "\n".join(paragraphs).strip()
    return {
        "status": "succeeded",
        "title": title,
        "content": content or "[文档为空]",
        "content_length": len(content),
        "truncated": total >= max_chars,
    }


def _extract_pptx(path: Path, title: str, max_chars: int) -> dict:
    """提取 .pptx 文本。"""
    from pptx import Presentation

    prs = Presentation(str(path))
    slides_text: list[str] = []
    total = 0

    for slide_num, slide in enumerate(prs.slides, 1):
        slide_lines: list[str] = [f"## 幻灯片 {slide_num}"]
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            for para in shape.text_frame.paragraphs:
                text = para.text.strip()
                if not text:
                    continue
                if total + len(text) + 1 > max_chars:
                    slide_lines.append("[截断]")
                    total = max_chars
                    break
                slide_lines.append(text)
                total += len(text) + 1
            if total >= max_chars:
                break
        slides_text.append("\n".join(slide_lines))
        if total >= max_chars:
            break

    # 尝试从第一张幻灯片提取标题
    if prs.slides:
        first = prs.slides[0]
        for shape in first.shapes:
            if shape.has_text_frame:
                t = shape.text_frame.paragraphs[0].text.strip() if shape.text_frame.paragraphs else ""
                if t:
                    title = t
                    break

    content = "\n\n".join(slides_text).strip()
    return {
        "status": "succeeded",
        "title": title,
        "content": content or "[演示文稿为空]",
        "content_length": len(content),
        "truncated": total >= max_chars,
    }


def _extract_xlsx(path: Path, title: str, max_chars: int) -> dict:
    """提取 .xlsx 文本，转 Markdown 表格。"""
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    sheets_text: list[str] = []
    total = 0

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        sheet_lines: list[str] = [f"## {sheet_name}"]
        for row in ws.iter_rows(values_only=True):
            cells = [str(c) if c is not None else "" for c in row]
            line = " | ".join(cells)
            if total + len(line) + 1 > max_chars:
                sheet_lines.append("[截断]")
                total = max_chars
                break
            sheet_lines.append(line)
            total += len(line) + 1
        sheets_text.append("\n".join(sheet_lines))
        if total >= max_chars:
            break

    wb.close()
    content = "\n\n".join(sheets_text).strip()
    return {
        "status": "succeeded",
        "title": title,
        "content": content or "[工作簿为空]",
        "content_length": len(content),
        "truncated": total >= max_chars,
    }


def _extract_text(path: Path, title: str, max_chars: int) -> dict:
    """提取纯文本 / Markdown 文件。"""
    raw = path.read_text(encoding="utf-8", errors="replace")
    truncated = len(raw) > max_chars
    content = raw[:max_chars]
    return {
        "status": "succeeded",
        "title": title,
        "content": content,
        "content_length": len(content),
        "truncated": truncated,
    }
