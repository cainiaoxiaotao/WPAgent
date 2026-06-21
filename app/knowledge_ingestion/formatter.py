"""知识格式化 — 将提取的内容转换为标准知识库 Markdown 格式。"""

from __future__ import annotations

import re
from datetime import datetime


def format_knowledge(
    title: str,
    content: str,
    *,
    category: str,
    source_url: str = "",
    source_file: str = "",
    source_type: str = "text",
    author: str = "",
    tags: list[str] | None = None,
) -> str:
    """将原始内容转换为标准知识库 Markdown 格式。

    格式:
        ---
        title: <标题>
        source: <来源 URL 或文件名>
        source_type: <text|url|file>
        author: <作者>
        category: <分类>
        tags: [tag1, tag2, ...]
        created: <时间戳>
        ---

        <正文>
    """
    tags = tags or []
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 构建元数据头
    meta_lines = ["---"]
    meta_lines.append(f"title: {_escape_yaml(title)}")
    if source_url:
        meta_lines.append(f"source_url: {_escape_yaml(source_url)}")
    if source_file:
        meta_lines.append(f"source_file: {_escape_yaml(source_file)}")
    if author:
        meta_lines.append(f"author: {_escape_yaml(author)}")
    meta_lines.append(f"source_type: {source_type}")
    meta_lines.append(f"category: {category}")
    if tags:
        meta_lines.append(f"tags: [{', '.join(tags)}]")
    meta_lines.append(f"created: {now}")
    meta_lines.append("---")
    meta_lines.append("")

    # 正文
    body = content.strip()

    # 如果内容已经是 Markdown（有标题层级），保持原样
    # 否则加一个 H1 标题
    if not body.startswith("#"):
        body = f"# {title}\n\n{body}"

    meta_lines.append(body)
    return "\n".join(meta_lines)


def _escape_yaml(value: str) -> str:
    """对 YAML 值做简单转义。"""
    if not value:
        return '""'
    if any(ch in value for ch in (":", "#", "{", "}", "[", "]", ",", "&", "*", "?", "|", "-", "<", ">", "=", "!", "%", "@", "`")):
        escaped = value.replace('"', '\\"')
        return f'"{escaped}"'
    return value


def clean_content(raw: str) -> str:
    """清理提取的文本：去多余空白、合并空行。"""
    # 移除控制字符（保留换行和制表符）
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", raw)
    # 合并连续空行为最多一个空行
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    # 去除每行首尾空白
    lines = [l.strip() for l in cleaned.split("\n")]
    cleaned = "\n".join(lines)
    return cleaned.strip()
