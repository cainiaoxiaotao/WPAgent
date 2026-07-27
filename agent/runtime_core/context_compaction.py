"""Token-budgeted context compaction for long-running agent loops.

The compactor only rewrites the in-memory messages sent to the LLM. Durable
Conversation messages, Trace events, artifacts, and readable logs remain the
authoritative history.
"""

from __future__ import annotations

import json
import math
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from agent.provider.base import Message


SUMMARY_MARKER = "[CONVERSATION_SUMMARY]"
SUMMARY_SYSTEM_PROMPT = """You compact an agent conversation into a factual rolling summary.
Output Markdown only. Preserve user requirements, confirmed decisions, completed work,
important IDs and paths, artifacts, software-run results, failures, corrections, blockers,
and the next action. Never claim an operation succeeded unless the source says it did.
Do not copy long logs or large tool payloads; retain only conclusions and durable references.
Use these headings when applicable:
## User Goal
## Confirmed Requirements
## Completed Work
## Key Decisions
## Lifecycle State
## Artifacts and Paths
## Software Runs
## Errors and Repairs
## User Corrections
## Blockers
## Next Action
"""


@dataclass
class ContextCompactionConfig:
    """Runtime limits controlling when and how context is compacted."""

    context_window: int = 128000
    max_output_tokens: int = 16384
    trigger_ratio: float = 0.75
    target_ratio: float = 0.50
    recent_units: int = 8
    emergency_recent_units: int = 3
    large_tool_result_chars: int = 4000
    tool_result_preview_chars: int = 1800
    summary_chunk_chars: int = 30000
    summary_max_tokens: int = 3500
    preserve_full_tool_names: tuple[str, ...] = ()
    use_llm_summary: bool = False

    def __post_init__(self) -> None:
        """Normalize invalid configuration to conservative values."""
        self.context_window = max(8192, int(self.context_window or 128000))
        self.max_output_tokens = max(256, int(self.max_output_tokens or 4096))
        if not 0.2 <= float(self.trigger_ratio) <= 0.95:
            self.trigger_ratio = 0.75
        if not 0.1 <= float(self.target_ratio) < float(self.trigger_ratio):
            self.target_ratio = min(0.50, float(self.trigger_ratio) - 0.10)
        self.recent_units = max(2, int(self.recent_units or 8))
        self.emergency_recent_units = max(
            1,
            min(int(self.emergency_recent_units or 3), self.recent_units),
        )

    @property
    def trigger_tokens(self) -> int:
        """Return the proactive compaction threshold."""
        output_safe_limit = self.context_window - self.max_output_tokens - 2048
        return max(
            4096,
            min(int(self.context_window * self.trigger_ratio), output_safe_limit),
        )

    @property
    def target_tokens(self) -> int:
        """Return the desired post-compaction input size."""
        return max(2048, int(self.context_window * self.target_ratio))


@dataclass
class MessageUnit:
    """An indivisible message group, including complete tool-call pairs."""

    messages: list[Message]
    complete: bool = True


@dataclass
class CompactionResult:
    """Observable result of one context-budget check."""

    changed: bool
    action: str
    before_tokens: int
    after_tokens: int
    summarized_units: int = 0
    shrunk_tool_results: int = 0
    emergency: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Return a serializable compaction event payload."""
        return {
            "action": self.action,
            "before_tokens": self.before_tokens,
            "after_tokens": self.after_tokens,
            "summarized_units": self.summarized_units,
            "shrunk_tool_results": self.shrunk_tool_results,
            "emergency": self.emergency,
        }


class ContextCompactor:
    """Compact Runtime messages before provider calls cross the token budget."""

    def __init__(
        self,
        provider: Any,
        config: ContextCompactionConfig,
        info_log: Callable[..., None] | None = None,
    ) -> None:
        """Bind a compactor to one provider and its context configuration."""
        self.provider = provider
        self.config = config
        self.info_log = info_log
        self._summary_cache: dict[tuple[str, str], str] = {}
        self._summary_lock = threading.RLock()

    def estimate_tokens(
        self,
        *,
        system_prompt: str,
        messages: list[Message],
        tool_schemas: list[dict[str, Any]],
    ) -> int:
        """Conservatively estimate tokens without a model-specific dependency."""
        total = self._estimate_text(system_prompt)
        for message in messages:
            rendered = json.dumps(
                message.to_dict(),
                ensure_ascii=False,
                separators=(",", ":"),
                default=str,
            )
            total += self._estimate_text(rendered) + 8
        if tool_schemas:
            rendered_tools = json.dumps(
                tool_schemas,
                ensure_ascii=False,
                separators=(",", ":"),
                default=str,
            )
            total += self._estimate_text(rendered_tools)
        return total

    def prepare(
        self,
        *,
        messages: list[Message],
        system_prompt: str,
        tool_schemas: list[dict[str, Any]],
        runtime_context: dict[str, Any] | None = None,
        project_id: str = "",
        conversation_id: str = "",
        agent_run_id: str = "",
        force: bool = False,
    ) -> CompactionResult:
        """Check the token budget and compact messages in place when required."""
        summary = self._get_persisted_summary(project_id, conversation_id)
        self._remove_summary_messages(messages)
        if summary:
            messages.insert(0, self._summary_message(summary))

        # Always measure the untouched context first. A tool result must remain
        # available in full while the complete prompt is still within budget.
        pre_shrunk = 0
        before_tokens = self.estimate_tokens(
            system_prompt=system_prompt,
            messages=messages,
            tool_schemas=tool_schemas,
        )
        self._log(
            "[CONTEXT_CHECK]: "
            f"force={str(force).lower()} "
            f"messages={len(messages)} "
            f"before_tokens={before_tokens} "
            f"trigger_tokens={self.config.trigger_tokens} "
            f"target_tokens={self.config.target_tokens} "
            f"summary_chars={len(summary)} "
            f"pre_shrunk_tool_results={pre_shrunk} "
            f"tools={len(tool_schemas)}",
            "[CONTEXT_CHECK]: "
            + json.dumps(
                {
                    "force": force,
                    "messages": len(messages),
                    "before_tokens": before_tokens,
                    "trigger_tokens": self.config.trigger_tokens,
                        "target_tokens": self.config.target_tokens,
                        "summary_chars": len(summary),
                        "pre_shrunk_tool_results": pre_shrunk,
                        "tools": len(tool_schemas),
                    "project_id": project_id,
                    "conversation_id": conversation_id,
                    "agent_run_id": agent_run_id,
                },
                ensure_ascii=False,
                default=str,
            ),
        )
        if not force and before_tokens < self.config.trigger_tokens:
            self._log(
                "[CONTEXT_DECISION]: action=none reason=below_trigger",
                "[CONTEXT_DECISION]: "
                + json.dumps(
                    {
                        "action": "none",
                        "reason": "below_trigger",
                        "before_tokens": before_tokens,
                        "trigger_tokens": self.config.trigger_tokens,
                    },
                    ensure_ascii=False,
                ),
            )
            return CompactionResult(
                changed=False,
                action="none",
                before_tokens=before_tokens,
                after_tokens=before_tokens,
            )

        units = self._build_units(messages)
        summary_units = [
            unit for unit in units if self._is_summary_message(unit.messages[0])
        ]
        content_units = [unit for unit in units if unit not in summary_units]
        keep_count = (
            self.config.emergency_recent_units
            if force
            else self.config.recent_units
        )
        compactable, retained = self._split_compactable_units(
            content_units,
            keep_count,
        )
        if not compactable and len(content_units) > 1:
            compactable, retained = self._split_compactable_units(
                content_units,
                1,
            )

        # Large results are shrunk only after the context crosses the budget,
        # and only in the old portion. The recent tail must survive one LLM
        # round intact so the model can actually use the file or command output.
        large_tool_stats = self._large_tool_result_stats(compactable)
        if large_tool_stats:
            shrinkable = sum(
                1
                for item in large_tool_stats
                if not item["preserved"] and not item["already_compacted"]
            )
            self._log(
                "[CONTEXT_TOOL_RESULTS]: "
                f"large={len(large_tool_stats)} "
                f"shrinkable={shrinkable} "
                f"preserved={sum(1 for item in large_tool_stats if item['preserved'])} "
                f"already_compacted={sum(1 for item in large_tool_stats if item['already_compacted'])}",
                "[CONTEXT_TOOL_RESULTS]: "
                + json.dumps(
                    large_tool_stats,
                    ensure_ascii=False,
                    default=str,
                ),
            )
        shrunk = self._shrink_large_tool_results(compactable)
        total_shrunk = pre_shrunk + shrunk
        self._replace_messages(messages, summary, content_units)
        after_shrink_tokens = self.estimate_tokens(
            system_prompt=system_prompt,
            messages=messages,
            tool_schemas=tool_schemas,
        )
        self._log(
            "[CONTEXT_AFTER_SHRINK]: "
            f"shrunk_tool_results={total_shrunk} "
            f"after_tokens={after_shrink_tokens} "
            f"trigger_tokens={self.config.trigger_tokens}",
            "[CONTEXT_AFTER_SHRINK]: "
            + json.dumps(
                {
                    "shrunk_tool_results": total_shrunk,
                    "before_tokens": before_tokens,
                    "after_tokens": after_shrink_tokens,
                    "trigger_tokens": self.config.trigger_tokens,
                },
                ensure_ascii=False,
            ),
        )
        if not force and after_shrink_tokens < self.config.trigger_tokens:
            result = CompactionResult(
                changed=total_shrunk > 0,
                action="tool_results" if total_shrunk else "none",
                before_tokens=before_tokens,
                after_tokens=after_shrink_tokens,
                shrunk_tool_results=total_shrunk,
            )
            if result.changed:
                self._persist_result(
                    result,
                    summary,
                    project_id,
                    conversation_id,
                    agent_run_id,
                )
            self._log(
                "[CONTEXT_DECISION]: "
                f"action={result.action} reason=below_trigger_after_shrink",
                "[CONTEXT_DECISION]: "
                + json.dumps(
                    {
                        **result.to_dict(),
                        "reason": "below_trigger_after_shrink",
                    },
                    ensure_ascii=False,
                ),
            )
            return result

        if compactable:
            transcript = self._render_units(compactable)
            self._log(
                "[CONTEXT_SUMMARY]: "
                f"compactable_units={len(compactable)} "
                f"retained_units={len(retained)} "
                f"transcript_chars={len(transcript)} "
                f"summary_chars={len(summary)}",
                "[CONTEXT_SUMMARY]: "
                + json.dumps(
                    {
                        "compactable_units": len(compactable),
                        "retained_units": len(retained),
                        "transcript_chars": len(transcript),
                        "summary_chars": len(summary),
                        "force": force,
                    },
                    ensure_ascii=False,
                ),
            )
            summary = self._summarize_rolling(
                existing_summary=summary,
                transcript=transcript,
                runtime_context=runtime_context or {},
            )
            self._replace_messages(messages, summary, retained)

        after_tokens = self.estimate_tokens(
            system_prompt=system_prompt,
            messages=messages,
            tool_schemas=tool_schemas,
        )
        if after_tokens > self.config.target_tokens and len(retained) > 1:
            extra, retained = self._split_compactable_units(retained, 1)
            if extra:
                extra_transcript = self._render_units(extra)
                self._log(
                    "[CONTEXT_SUMMARY]: "
                    f"compactable_units={len(extra)} "
                    f"retained_units={len(retained)} "
                    f"transcript_chars={len(extra_transcript)} "
                    "reason=above_target_after_summary",
                    "[CONTEXT_SUMMARY]: "
                    + json.dumps(
                        {
                            "compactable_units": len(extra),
                            "retained_units": len(retained),
                            "transcript_chars": len(extra_transcript),
                            "reason": "above_target_after_summary",
                            "after_tokens": after_tokens,
                            "target_tokens": self.config.target_tokens,
                        },
                        ensure_ascii=False,
                    ),
                )
                summary = self._summarize_rolling(
                    existing_summary=summary,
                    transcript=extra_transcript,
                    runtime_context=runtime_context or {},
                )
                compactable.extend(extra)
                self._replace_messages(messages, summary, retained)
                after_tokens = self.estimate_tokens(
                    system_prompt=system_prompt,
                    messages=messages,
                    tool_schemas=tool_schemas,
                )

        action = "emergency_summary" if force else "rolling_summary"
        changed = bool(compactable or total_shrunk)
        result = CompactionResult(
            changed=changed,
            action=action if changed else "none",
            before_tokens=before_tokens,
            after_tokens=after_tokens,
            summarized_units=len(compactable),
            shrunk_tool_results=total_shrunk,
            emergency=force,
        )
        if changed:
            self._set_cached_summary(project_id, conversation_id, summary)
            self._persist_result(
                result,
                summary,
                project_id,
                conversation_id,
                agent_run_id,
            )
        self._log(
            "[CONTEXT_RESULT]: "
            f"action={result.action} "
            f"changed={str(result.changed).lower()} "
            f"before_tokens={result.before_tokens} "
            f"after_tokens={result.after_tokens} "
            f"summarized_units={result.summarized_units} "
            f"shrunk_tool_results={result.shrunk_tool_results}",
            "[CONTEXT_RESULT]: "
            + json.dumps(result.to_dict(), ensure_ascii=False),
        )
        return result

    @staticmethod
    def is_context_overflow(exc: Exception) -> bool:
        """Recognize common context-window errors from compatible providers."""
        text = str(exc).lower()
        markers = (
            "context length",
            "context_length_exceeded",
            "maximum context",
            "max context",
            "too many tokens",
            "prompt is too long",
            "input is too long",
            "maximum token",
        )
        return any(marker in text for marker in markers)

    @staticmethod
    def _estimate_text(text: str) -> int:
        """Estimate ASCII at four chars/token and non-ASCII at one/token."""
        if not text:
            return 0
        ascii_chars = sum(1 for char in text if ord(char) < 128)
        return math.ceil(ascii_chars / 4) + (len(text) - ascii_chars)

    @staticmethod
    def _is_summary_message(message: Message) -> bool:
        """Return whether a Message is an injected rolling summary."""
        content = message.content if isinstance(message.content, str) else ""
        return content.startswith(SUMMARY_MARKER)

    def _remove_summary_messages(self, messages: list[Message]) -> None:
        """Remove old injected summaries so only one rolling summary remains."""
        messages[:] = [
            message for message in messages if not self._is_summary_message(message)
        ]

    @staticmethod
    def _summary_message(summary: str) -> Message:
        """Represent a provider-neutral summary as a clearly marked context message."""
        return Message(
            role="user",
            content=f"{SUMMARY_MARKER}\n{summary.strip()}",
        )

    def _build_units(self, messages: list[Message]) -> list[MessageUnit]:
        """Group assistant tool calls and their tool results as indivisible units."""
        units: list[MessageUnit] = []
        index = 0
        while index < len(messages):
            message = messages[index]
            if message.role == "assistant" and message.tool_calls:
                expected = {tool_call.id for tool_call in message.tool_calls}
                found: set[str] = set()
                grouped = [message]
                cursor = index + 1
                while cursor < len(messages) and messages[cursor].role == "tool":
                    tool_message = messages[cursor]
                    grouped.append(tool_message)
                    if tool_message.tool_call_id in expected:
                        found.add(tool_message.tool_call_id)
                    cursor += 1
                units.append(MessageUnit(grouped, complete=expected <= found))
                index = cursor
                continue
            units.append(MessageUnit([message], complete=message.role != "tool"))
            index += 1
        return units

    @staticmethod
    def _split_compactable_units(
        units: list[MessageUnit],
        keep_count: int,
    ) -> tuple[list[MessageUnit], list[MessageUnit]]:
        """Split old complete units from a protected recent tail."""
        if len(units) <= keep_count:
            return [], list(units)
        boundary = len(units) - keep_count
        for index, unit in enumerate(units[:boundary]):
            if not unit.complete:
                boundary = index
                break
        return list(units[:boundary]), list(units[boundary:])

    def _shrink_large_tool_results(
        self,
        units: list[MessageUnit],
    ) -> int:
        """Replace large tool payloads with deterministic compact records."""
        changed = 0
        for unit in units:
            if not unit.complete:
                continue
            for message in unit.messages:
                if message.role != "tool" or not isinstance(message.content, str):
                    continue
                if self._is_preserved_tool_message(message):
                    continue
                if self._is_compacted_tool_content(message.content):
                    continue
                if len(message.content) <= self.config.large_tool_result_chars:
                    continue
                message.content = self._compact_tool_content(
                    message.content,
                    message.name or "tool",
                )
                changed += 1
        return changed

    def _large_tool_result_stats(
        self,
        units: list[MessageUnit],
    ) -> list[dict[str, Any]]:
        """Return diagnostics for tool messages larger than the shrink threshold."""
        stats: list[dict[str, Any]] = []
        for unit_index, unit in enumerate(units):
            for message in unit.messages:
                if message.role != "tool" or not isinstance(message.content, str):
                    continue
                if len(message.content) <= self.config.large_tool_result_chars:
                    continue
                stats.append({
                    "unit_index": unit_index,
                    "tool": message.name or "tool",
                    "tool_call_id": message.tool_call_id,
                    "chars": len(message.content),
                    "complete_unit": unit.complete,
                    "preserved": self._is_preserved_tool_message(message),
                    "already_compacted": self._is_compacted_tool_content(
                        message.content
                    ),
                })
        return stats

    def _is_preserved_tool_message(self, message: Message) -> bool:
        """Return whether this tool result must remain available in full."""
        tool_name = message.name or ""
        return tool_name in set(self.config.preserve_full_tool_names)

    @staticmethod
    def _is_compacted_tool_content(content: str) -> bool:
        """Return whether a tool message has already been deterministically shrunk."""
        if '"_context_compacted":true' in content.replace(" ", ""):
            return True
        try:
            payload = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            return False
        return isinstance(payload, dict) and payload.get("_context_compacted") is True

    def _compact_tool_content(self, content: str, tool_name: str) -> str:
        """Keep status, identifiers, paths, errors, and short output previews."""
        original_chars = len(content)
        try:
            payload = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            payload = None

        if isinstance(payload, dict):
            compacted: dict[str, Any] = {
                "_context_compacted": True,
                "tool": tool_name,
                "original_chars": original_chars,
            }
            priority_keys = {
                "status", "error", "error_type", "message", "summary",
                "exit_code", "artifact_id", "project_id", "conversation_id",
                "simulation_case_id", "workflow_step_id", "software_run_id",
                "config_version_id", "download_run_id", "trace_id", "count",
                "path", "local_path", "remote_path", "cwd",
            }
            for key, value in payload.items():
                if key in priority_keys or key.endswith("_id") or key.endswith("_path"):
                    compacted[key] = self._short_value(value)
            for key in ("stderr", "stdout", "content", "result"):
                if key in payload:
                    compacted[f"{key}_preview"] = self._preview(payload[key])
            if "loaded_skills" in payload and isinstance(payload["loaded_skills"], list):
                compacted["loaded_skills"] = [
                    {
                        "name": item.get("name"),
                        "path": item.get("path"),
                        "tool_groups": (
                            item.get("metadata", {}).get("tool_groups", [])
                            if isinstance(item, dict)
                            else []
                        ),
                    }
                    for item in payload["loaded_skills"]
                    if isinstance(item, dict)
                ]
            return json.dumps(compacted, ensure_ascii=False)

        return json.dumps(
            {
                "_context_compacted": True,
                "tool": tool_name,
                "original_chars": original_chars,
                "content_preview": self._preview(content),
            },
            ensure_ascii=False,
        )

    def _short_value(self, value: Any) -> Any:
        """Bound large values retained in a deterministic tool summary."""
        if isinstance(value, str):
            return self._preview(value)
        if isinstance(value, list):
            return value[:20]
        if isinstance(value, dict):
            return dict(list(value.items())[:20])
        return value

    def _preview(self, value: Any) -> str:
        """Return a bounded head-and-tail preview for large values."""
        text = value if isinstance(value, str) else json.dumps(
            value,
            ensure_ascii=False,
            default=str,
        )
        limit = self.config.tool_result_preview_chars
        if len(text) <= limit:
            return text
        half = max(1, limit // 2)
        return f"{text[:half]}\n...[omitted]...\n{text[-half:]}"

    @staticmethod
    def _render_units(units: list[MessageUnit]) -> str:
        """Serialize compactable units for the summarizer."""
        rendered: list[str] = []
        for unit in units:
            for message in unit.messages:
                rendered.append(json.dumps(
                    message.to_dict(),
                    ensure_ascii=False,
                    separators=(",", ":"),
                    default=str,
                ))
        return "\n".join(rendered)

    def _summarize_rolling(
        self,
        *,
        existing_summary: str,
        transcript: str,
        runtime_context: dict[str, Any],
    ) -> str:
        """Update a rolling summary in bounded chunks, with deterministic fallback."""
        if not transcript.strip():
            return existing_summary
        if not self.config.use_llm_summary:
            return self._fallback_summary(
                existing_summary,
                transcript,
                runtime_context,
            ).strip()
        chunks = [
            transcript[index:index + self.config.summary_chunk_chars]
            for index in range(0, len(transcript), self.config.summary_chunk_chars)
        ]
        summary = existing_summary
        for chunk in chunks:
            try:
                summary = self._call_summary_model(
                    summary,
                    chunk,
                    runtime_context,
                )
            except Exception:
                summary = self._fallback_summary(
                    summary,
                    chunk,
                    runtime_context,
                )
        return summary.strip()

    def _call_summary_model(
        self,
        existing_summary: str,
        transcript: str,
        runtime_context: dict[str, Any],
    ) -> str:
        """Call the same provider without tools to update one summary chunk."""
        prompt = (
            "Runtime context:\n"
            f"{json.dumps(runtime_context, ensure_ascii=False, default=str)}\n\n"
            "Existing rolling summary:\n"
            f"{existing_summary or '(none)'}\n\n"
            "New conversation segment:\n"
            f"{transcript}\n\n"
            "Return the updated rolling summary."
        )
        self._log(
            f"[LLM_COMPACT_Input]: chars={len(prompt)}",
            f"[LLM_COMPACT_Input]: chars={len(prompt)}",
        )
        config = self.provider.config
        old_system_prompt = config.system_prompt
        old_max_tokens = config.max_tokens
        with self._summary_lock:
            try:
                config.system_prompt = SUMMARY_SYSTEM_PROMPT
                config.max_tokens = min(
                    old_max_tokens,
                    self.config.summary_max_tokens,
                )
                response = self.provider.chat(
                    messages=[Message(role="user", content=prompt)],
                    tools=None,
                    temperature=0.0,
                )
            finally:
                config.system_prompt = old_system_prompt
                config.max_tokens = old_max_tokens
        if not response.content.strip():
            raise RuntimeError("context summary model returned empty content")
        self._log(
            f"[LLM_COMPACT_Output]: chars={len(response.content)}",
            f"[LLM_COMPACT_Output]: chars={len(response.content)}",
        )
        return response.content.strip()

    def _log(self, display_message: str, full_message: str) -> None:
        """Write terminal and readable-log messages for one compaction event."""
        if self.info_log is None:
            return
        try:
            self.info_log(display_message, full_message)
        except TypeError:
            self.info_log(display_message)

    def _fallback_summary(
        self,
        existing_summary: str,
        transcript: str,
        runtime_context: dict[str, Any],
    ) -> str:
        """Produce a bounded deterministic summary when the model call fails."""
        pieces = ["## Lifecycle State"]
        pieces.append(json.dumps(runtime_context, ensure_ascii=False, default=str))
        if existing_summary:
            pieces.extend(["\n## Previous Summary", existing_summary[-8000:]])
        pieces.extend([
            "\n## Compacted History",
            self._bounded_text(transcript, 12000),
        ])
        return "\n".join(pieces)

    @staticmethod
    def _bounded_text(text: str, limit: int) -> str:
        """Bound fallback text while retaining both beginning and end."""
        if len(text) <= limit:
            return text
        half = limit // 2
        return f"{text[:half]}\n...[omitted]...\n{text[-half:]}"

    def _replace_messages(
        self,
        messages: list[Message],
        summary: str,
        units: list[MessageUnit],
    ) -> None:
        """Replace in-memory context with one summary and retained raw units."""
        replacement: list[Message] = []
        if summary:
            replacement.append(self._summary_message(summary))
        for unit in units:
            replacement.extend(unit.messages)
        messages[:] = replacement

    def _get_persisted_summary(
        self,
        project_id: str,
        conversation_id: str,
    ) -> str:
        """Load Conversation.summary once per conversation."""
        if not project_id or not conversation_id:
            return ""
        key = (project_id, conversation_id)
        if key in self._summary_cache:
            return self._summary_cache[key]
        try:
            from app.common.conversation import ConversationManager

            conversation = ConversationManager.get_conversation(
                project_id,
                conversation_id,
            )
            summary = conversation.summary if conversation else ""
        except Exception:
            summary = ""
        self._summary_cache[key] = summary or ""
        return self._summary_cache[key]

    def _set_cached_summary(
        self,
        project_id: str,
        conversation_id: str,
        summary: str,
    ) -> None:
        """Update the in-process summary cache when lifecycle IDs are available."""
        if project_id and conversation_id:
            self._summary_cache[(project_id, conversation_id)] = summary

    def _persist_result(
        self,
        result: CompactionResult,
        summary: str,
        project_id: str,
        conversation_id: str,
        agent_run_id: str,
    ) -> None:
        """Persist rolling summary metadata and a Trace event when possible."""
        payload = {
            **result.to_dict(),
            "compacted_at": datetime.now().isoformat(),
        }
        if (
            project_id
            and conversation_id
            and summary
            and result.summarized_units > 0
        ):
            try:
                from app.common.conversation import ConversationManager
                from app.common.message import MessageManager

                conversation = ConversationManager.get_conversation(
                    project_id,
                    conversation_id,
                )
                previous = (
                    conversation.metadata.get("context_compaction", {})
                    if conversation
                    else {}
                )
                payload["version"] = int(previous.get("version", 0)) + 1
                payload["covered_message_count"] = len(
                    MessageManager.list_messages(project_id, conversation_id)
                )
                ConversationManager.update_conversation(
                    project_id,
                    conversation_id,
                    {
                        "summary": summary,
                        "metadata": {"context_compaction": payload},
                    },
                )
            except Exception:
                pass
        if project_id and conversation_id and agent_run_id:
            try:
                from app.common.trace import TraceManager

                if TraceManager.get_trace(project_id, conversation_id, agent_run_id):
                    TraceManager.append_event(
                        project_id,
                        conversation_id,
                        agent_run_id,
                        "context_compacted",
                        "runtime",
                        payload,
                    )
            except Exception:
                pass
