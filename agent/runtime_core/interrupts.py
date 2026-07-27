"""Interrupt handling helpers."""

from __future__ import annotations

import signal
import threading


# 注册 Ctrl+C 中断处理，把状态写入 Runtime 持有的 Event。
def setup_interrupt_handlers(interrupted: threading.Event) -> None:
    """Register SIGINT handler for interactive CLI runs."""

    def _on_sigint(signum, frame):
        interrupted.set()
        signal.signal(signal.SIGINT, signal.default_int_handler)

    try:
        signal.signal(signal.SIGINT, _on_sigint)
    except (ValueError, AttributeError):
        pass
