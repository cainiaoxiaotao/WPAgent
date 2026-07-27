"""Small shared helpers for API route modules."""

from __future__ import annotations

from datetime import datetime
import re
from pathlib import Path

from fastapi import HTTPException


_SAFE_ID = re.compile(r"[A-Za-z0-9_.-]+")


# 生成当天日期字符串，用于默认标题等轻量元数据。
def today() -> str:
    return datetime.now().strftime("%Y%m%d")


# 校验 API 路径或请求体里的 ID，避免空值和路径穿越字符进入状态层。
def validate_id(value: str, label: str) -> str:
    if not _SAFE_ID.fullmatch(value or ""):
        raise HTTPException(status_code=400, detail=f"非法{label}")
    return value


# 合并嵌套配置字典，只覆盖请求里明确传入的字段。
def deep_merge(base: dict, updates: dict) -> dict:
    result = dict(base)
    for key, value in updates.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


# 从 Markdown 文件中提取第一个一级标题。
def extract_markdown_title(path: Path) -> str:
    try:
        for line in path.read_text("utf-8").splitlines():
            line = line.strip()
            if line.startswith("# ") and not line.startswith("## "):
                return line[2:].strip()
    except OSError:
        pass
    return path.stem
