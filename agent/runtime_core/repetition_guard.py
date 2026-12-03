"""Guards against repeated context-loading actions within one AgentRun."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any


@dataclass
class RuntimeRepetitionGuard:
    """Remember context already delivered during the current AgentRun."""

    delivered_skill_names: set[str] = field(default_factory=set)
    successful_read_signatures: set[str] = field(default_factory=set)
    consecutive_context_only_rounds: int = 0
    _round_tool_count: int = 0
    _round_duplicate_context_count: int = 0

    def reset(self) -> None:
        """Clear all per-AgentRun repetition state."""
        self.delivered_skill_names.clear()
        self.successful_read_signatures.clear()
        self.consecutive_context_only_rounds = 0
        self._round_tool_count = 0
        self._round_duplicate_context_count = 0

    def begin_tool_round(self, tool_count: int) -> None:
        """Start observing whether one complete tool round makes progress."""
        self._round_tool_count = tool_count
        self._round_duplicate_context_count = 0

    def observe_tool_call(self, *, duplicate_context: bool) -> None:
        """Record whether one tool call only requested context already present."""
        if duplicate_context:
            self._round_duplicate_context_count += 1

    def finish_tool_round(self) -> str:
        """Return none, warn, or force_final for the completed tool round."""
        context_only = (
            self._round_tool_count > 0
            and self._round_duplicate_context_count == self._round_tool_count
        )
        if context_only:
            self.consecutive_context_only_rounds += 1
        else:
            self.consecutive_context_only_rounds = 0
        self._round_tool_count = 0
        self._round_duplicate_context_count = 0
        if self.consecutive_context_only_rounds >= 2:
            return "force_final"
        if self.consecutive_context_only_rounds == 1:
            return "warn"
        return "none"

    def remember_skills(self, skill_names: list[str]) -> None:
        """Mark Skill bodies that are already available to the current LLM run."""
        self.delivered_skill_names.update(skill_names)

    def repeated_skill_names(self, skill_names: list[str]) -> set[str]:
        """Return requested Skill names whose bodies were already delivered."""
        return set(skill_names).intersection(self.delivered_skill_names)

    def duplicate_read_result(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
    ) -> str | None:
        """Return a compact tool result for an identical successful file read."""
        signature = self._read_signature(tool_name, tool_input)
        if signature is None or signature not in self.successful_read_signatures:
            return None
        return json.dumps(
            {
                "status": "ok",
                "cached": True,
                "path": tool_input.get("path", ""),
                "message": (
                    "该文件片段已在本次 AgentRun 中读取，内容仍在当前上下文中。"
                    "请直接使用已有内容继续任务，不要用相同参数重复读取。"
                ),
            },
            ensure_ascii=False,
        )

    def remember_read_result(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
        result_str: str,
    ) -> None:
        """Remember one file read only when it returned usable content."""
        signature = self._read_signature(tool_name, tool_input)
        if signature is None or self._result_is_failure(result_str):
            return
        self.successful_read_signatures.add(signature)

    @staticmethod
    def _read_signature(
        tool_name: str,
        tool_input: dict[str, Any],
    ) -> str | None:
        """Build a stable signature for the exact read_file segment requested."""
        if tool_name != "read_file":
            return None
        raw_path = tool_input.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            return None
        normalized_path = os.path.normcase(
            os.path.normpath(raw_path.strip())
        ).replace("\\", "/")
        return json.dumps(
            {
                "path": normalized_path,
                "offset": tool_input.get("offset", 0),
                "max_lines": tool_input.get("max_lines"),
            },
            sort_keys=True,
            ensure_ascii=False,
        )

    @staticmethod
    def _result_is_failure(result_str: str) -> bool:
        """Return whether a tool result explicitly reports a failed read."""
        try:
            payload = json.loads(result_str)
        except (json.JSONDecodeError, TypeError):
            return False
        if not isinstance(payload, dict):
            return False
        return payload.get("status") in {"failed", "error", "rejected"}
