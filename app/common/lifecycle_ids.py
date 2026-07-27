"""Shared helpers for lifecycle identifier validation."""

from __future__ import annotations

from typing import Any


PLACEHOLDER_LIFECYCLE_IDS = frozenset({
    "",
    "none",
    "null",
    "undefined",
    "nil",
    "na",
    "n/a",
    "无",
    "暂无",
    "未设置",
    "不存在",
})


# 判断一个生命周期 ID 是否只是占位文本，而不是可持久化的真实 ID。
def is_placeholder_lifecycle_id(value: Any) -> bool:
    """Return True when a value means no lifecycle object is selected."""
    if value is None:
        return True
    if not isinstance(value, str):
        return False
    text = value.strip()
    if text.startswith("__") and text.endswith("__"):
        return True
    return text.lower() in PLACEHOLDER_LIFECYCLE_IDS


# 将外部输入的生命周期 ID 标准化；占位值统一变成空字符串。
def normalize_lifecycle_id(value: Any) -> str:
    """Normalize lifecycle IDs from LLM/tool input before using them."""
    if is_placeholder_lifecycle_id(value):
        return ""
    return str(value).strip()
