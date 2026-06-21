"""模块级事件发射桥接。

供工具层函数（如 provider_wrf._poll）通过模块变量发射事件，
避免将 emit 回调层层穿透传入工具函数签名。
"""

from __future__ import annotations

_emit_fn = None


def set_emit(fn):
    """设置当前事件发射函数（由 runtime.py 在 fn.entrypoint() 前调用）。"""
    global _emit_fn
    _emit_fn = fn


def emit(event_type: str, data: dict | None = None):
    """发射事件（如果已注册 emit_fn）。"""
    if _emit_fn:
        _emit_fn(event_type, data or {})
