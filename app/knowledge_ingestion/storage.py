"""知识存储 — 写入 / 查询 / 删除用户贡献的知识库条目。"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

# 知识库根目录（与 knowledge_tools.py 保持一致）
_V4_ROOT = Path(__file__).resolve().parent.parent.parent
KNOWLEDGE_DIR = _V4_ROOT / "knowledge"
USER_DIR = KNOWLEDGE_DIR / "user"

# 允许的知识类别子目录
_ALLOWED_CATEGORIES = {
    "namelist",
    "physics",
    "palm",
    "troubleshooting",
    "constraints",
    "data",
    "experience",
    "uncategorized",
}


def get_user_knowledge_dir() -> Path:
    """返回用户知识库根目录。"""
    USER_DIR.mkdir(parents=True, exist_ok=True)
    for cat in _ALLOWED_CATEGORIES:
        (USER_DIR / cat).mkdir(parents=True, exist_ok=True)
    return USER_DIR


def sanitize_filename(title: str) -> str:
    """将标题转为安全的文件名。"""
    # 只保留字母、数字、中文、空格、连字符、下划线
    safe = re.sub(r"[^\w\s\-_一-鿿]", "", title)
    safe = safe.strip().replace(" ", "_")[:80]
    if not safe:
        safe = "untitled"
    return safe


def save_knowledge(
    title: str,
    content: str,
    *,
    category: str = "uncategorized",
    source_url: str = "",
    source_file: str = "",
    source_type: str = "text",
    author: str = "user",
    tags: list[str] | None = None,
) -> dict:
    """将知识写入 knowledge/user/{category}/ 目录。

    Returns:
        {"status": "saved", "path": ..., "category": ..., "filename": ...}
        或 {"status": "failed", "error": ...}
    """
    cat = category.lower() if category in _ALLOWED_CATEGORIES else "uncategorized"
    get_user_knowledge_dir()  # 确保目录存在

    # 格式化内容
    from app.knowledge_ingestion.formatter import format_knowledge

    formatted = format_knowledge(
        title=title,
        content=content,
        category=cat,
        source_url=source_url,
        source_file=source_file,
        source_type=source_type,
        author=author,
        tags=tags,
    )

    # 生成文件名
    safe_title = sanitize_filename(title)
    date_tag = datetime.now().strftime("%Y%m%d")
    filename = f"{date_tag}_{safe_title}.md"
    filepath = USER_DIR / cat / filename

    # 检查重复
    if filepath.exists():
        logger.info("文件已存在，追加时间戳: %s", filename)
        filename = f"{date_tag}_{safe_title}_{datetime.now().strftime('%H%M%S')}.md"
        filepath = USER_DIR / cat / filename

    filepath.write_text(formatted, encoding="utf-8")
    logger.info("知识已保存: %s", filepath)

    return {
        "status": "saved",
        "path": str(filepath),
        "category": cat,
        "filename": filename,
        "title": title,
        "content_length": len(formatted),
    }


def list_user_knowledge(category: str = "") -> list[dict]:
    """列出用户导入的知识。

    Args:
        category: 分类筛选，空=全部

    Returns:
        [{topic, file, size, category, created, title}, ...]
    """
    get_user_knowledge_dir()
    results: list[dict] = []

    if category:
        dirs = [USER_DIR / category.lower()] if category.lower() in _ALLOWED_CATEGORIES else []
    else:
        dirs = [USER_DIR / c for c in _ALLOWED_CATEGORIES]

    for d in dirs:
        if not d.exists():
            continue
        for f in sorted(d.rglob("*.md")):
            try:
                title, created = _read_metadata(f)
                results.append({
                    "topic": str(f.relative_to(KNOWLEDGE_DIR).with_suffix("")),
                    "file": str(f.relative_to(KNOWLEDGE_DIR)),
                    "size": f.stat().st_size,
                    "category": d.name,
                    "title": title,
                    "created": created,
                })
            except Exception as e:
                logger.warning("读取 %s 元数据失败: %s", f, e)

    return results


def delete_user_knowledge(filename: str) -> dict:
    """删除用户知识文件。

    安全限制: 只能删除 knowledge/user/ 下的文件。
    """
    # 路径穿越防护
    clean = filename.replace("..", "").lstrip("/").lstrip("\\")
    target = (KNOWLEDGE_DIR / clean).resolve()

    # 安全校验：必须在 knowledge/user/ 目录下
    try:
        target.relative_to(USER_DIR.resolve())
    except ValueError:
        return {"status": "failed", "error": "只能删除 user/ 目录下的知识文件"}

    if not target.exists():
        return {"status": "failed", "error": f"文件不存在: {target.name}"}

    target.unlink()
    logger.info("已删除知识: %s", target)
    return {"status": "deleted", "path": str(target)}


def _read_metadata(filepath: Path) -> tuple[str, str]:
    """从知识文件读取标题和创建时间。"""
    title = filepath.stem  # 默认从文件名取
    created = ""
    content = filepath.read_text(encoding="utf-8", errors="replace")

    # 解析 YAML 头
    if content.startswith("---"):
        end = content.find("---", 3)
        if end > 0:
            header = content[3:end].strip()
            for line in header.split("\n"):
                line = line.strip()
                if line.startswith("title:"):
                    title = line[6:].strip().strip('"')
                elif line.startswith("created:"):
                    created = line[8:].strip()
                elif line.startswith("category:"):
                    pass  # 可以扩展

    return title, created
