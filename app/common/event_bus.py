"""EventBus — 轻量事件总线。

事件以 JSONL 格式写入 case 下的 logs/events.jsonl。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.common.state import StateManager


class EventBus:
    """轻量事件总线。"""

    @staticmethod
    def _events_path(project_id: str, case_id: str) -> tuple[str, ...]:
        return (project_id, "cases", case_id, "logs", "events.jsonl")

    @classmethod
    def emit(
        cls,
        event_type: str,
        payload: dict[str, Any],
        project_id: str | None = None,
        case_id: str | None = None,
    ) -> dict[str, Any]:
        """发射一个事件。需要 project_id 和 case_id 才能持久化。"""
        event: dict[str, Any] = {
            "event_id": str(uuid.uuid4())[:12],
            "event_type": event_type,
            "payload": payload,
            "timestamp": datetime.now().isoformat(),
            "project_id": project_id,
            "case_id": case_id,
        }
        if project_id and case_id:
            StateManager.append_jsonl(
                event, *cls._events_path(project_id, case_id)
            )
        return event

    @classmethod
    def list_events(
        cls,
        project_id: str | None = None,
        case_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """列出事件。必须指定 project_id 和 case_id 才能从磁盘读取。"""
        if not project_id or not case_id:
            return []
        return StateManager.read_jsonl(
            *cls._events_path(project_id, case_id)
        )
