"""Tests for token-budgeted Runtime context compaction."""

from __future__ import annotations

import json

import pytest

from agent.provider.base import Message, ProviderConfig, Response, ToolCall
from agent.records.conversation_records import (
    append_user_message,
    load_conversation,
    load_conversation_messages,
)
from agent.runtime_core.context_compaction import (
    CompactionResult,
    ContextCompactionConfig,
    ContextCompactor,
)
from agent.runtime_core.llm_calls import call_llm_round
from app.common.conversation import ConversationManager
from app.common.project import ProjectManager
from app.common.state import StateManager


class _SummaryProvider:
    """Provider that returns a deterministic rolling summary."""

    def __init__(self):
        self.config = ProviderConfig(
            provider="test",
            model="test-model",
            api_key="test",
            system_prompt="runtime prompt",
            max_tokens=1024,
            context_window=8192,
        )
        self.calls: list[dict] = []

    def chat(self, messages, tools=None, temperature=None):
        self.calls.append({
            "messages": messages,
            "tools": tools,
            "temperature": temperature,
            "system_prompt": self.config.system_prompt,
        })
        return Response(content="## User Goal\nContinue the verified WRF workflow.")


def _small_config() -> ContextCompactionConfig:
    """Return a small context window suitable for deterministic tests."""
    return ContextCompactionConfig(
        context_window=8192,
        max_output_tokens=1024,
        trigger_ratio=0.50,
        target_ratio=0.30,
        recent_units=2,
        emergency_recent_units=1,
        large_tool_result_chars=1000,
        tool_result_preview_chars=300,
        summary_chunk_chars=50000,
    )


def test_compaction_summarizes_old_units_and_preserves_recent_messages():
    """Old tool-call pairs disappear together while the recent tail stays raw."""
    provider = _SummaryProvider()
    compactor = ContextCompactor(provider, _small_config())
    messages = [
        Message(role="user", content="old requirement " + "A" * 24000),
        Message(
            role="assistant",
            content="",
            tool_calls=[ToolCall(id="call_old", name="ssh_execute", input={})],
        ),
        Message(
            role="tool",
            name="ssh_execute",
            tool_call_id="call_old",
            content=json.dumps({"status": "ok", "stdout": "X" * 8000}),
        ),
        Message(role="user", content="latest request"),
        Message(role="assistant", content="latest answer"),
    ]

    result = compactor.prepare(
        messages=messages,
        system_prompt="runtime prompt",
        tool_schemas=[],
        runtime_context={"simulation_case_id": "sim_test"},
    )

    assert result.changed is True
    assert result.action == "rolling_summary"
    assert result.summarized_units >= 2
    assert messages[0].content.startswith("[CONVERSATION_SUMMARY]")
    assert messages[-1].content == "latest answer"
    assert not any(message.tool_call_id == "call_old" for message in messages)
    assert provider.calls == []


def test_incomplete_tool_call_is_never_split_or_summarized():
    """An assistant tool call without all results remains verbatim."""
    provider = _SummaryProvider()
    compactor = ContextCompactor(provider, _small_config())
    pending = Message(
        role="assistant",
        content="pending",
        tool_calls=[ToolCall(id="pending", name="run_wrf", input={})],
    )
    messages = [
        Message(role="user", content="old " + "A" * 12000),
        pending,
        Message(role="user", content="later context"),
        Message(role="assistant", content="later response"),
    ]

    compactor.prepare(
        messages=messages,
        system_prompt="runtime prompt",
        tool_schemas=[],
        force=True,
    )

    assert pending in messages
    assert pending.tool_calls[0].id == "pending"


def test_large_tool_result_stays_full_below_compaction_threshold():
    """A readable file must not be truncated while the prompt is within budget."""
    provider = _SummaryProvider()
    compactor = ContextCompactor(provider, _small_config())
    file_content = "source line\n" * 300
    messages = [
        Message(role="user", content="inspect this file"),
        Message(
            role="assistant",
            content="",
            tool_calls=[ToolCall(id="read_recent", name="read_file", input={})],
        ),
        Message(
            role="tool",
            name="read_file",
            tool_call_id="read_recent",
            content=file_content,
        ),
    ]

    result = compactor.prepare(
        messages=messages,
        system_prompt="runtime prompt",
        tool_schemas=[],
    )

    assert result.changed is False
    assert result.action == "none"
    assert messages[-1].content == file_content
    assert "_context_compacted" not in messages[-1].content


def test_compaction_preserves_recent_large_tool_result():
    """When compaction is needed, the newest file result remains available in full."""
    provider = _SummaryProvider()
    compactor = ContextCompactor(provider, _small_config())
    recent_file_content = "important definition\n" * 400
    messages = [
        Message(role="user", content="old context " + "A" * 24000),
        Message(
            role="assistant",
            content="",
            tool_calls=[ToolCall(id="old_call", name="ssh_execute", input={})],
        ),
        Message(
            role="tool",
            name="ssh_execute",
            tool_call_id="old_call",
            content="old output " + "X" * 8000,
        ),
        Message(role="user", content="read the implementation"),
        Message(
            role="assistant",
            content="",
            tool_calls=[ToolCall(id="read_recent", name="read_file", input={})],
        ),
        Message(
            role="tool",
            name="read_file",
            tool_call_id="read_recent",
            content=recent_file_content,
        ),
    ]

    result = compactor.prepare(
        messages=messages,
        system_prompt="runtime prompt",
        tool_schemas=[],
    )

    recent_result = next(
        message for message in messages if message.tool_call_id == "read_recent"
    )
    assert result.changed is True
    assert recent_result.content == recent_file_content
    assert "_context_compacted" not in recent_result.content


def test_compaction_persists_conversation_summary_and_metadata(tmp_path):
    """Rolling summaries are stored on Conversation without deleting raw history."""
    previous_root = StateManager._projects_root
    StateManager._projects_root = tmp_path / "projects"
    try:
        ProjectManager.create_project("project_test")
        ConversationManager.create_conversation(
            "project_test",
            "conversation_test",
        )
        for index in range(5):
            append_user_message(
                "project_test",
                "conversation_test",
                f"old-{index} " + "A" * 3000,
            )
        provider = _SummaryProvider()
        compactor = ContextCompactor(provider, _small_config())
        messages = load_conversation_messages(
            "project_test",
            "conversation_test",
        )

        result = compactor.prepare(
            messages=messages,
            system_prompt="runtime prompt",
            tool_schemas=[],
            runtime_context={"project_id": "project_test"},
            project_id="project_test",
            conversation_id="conversation_test",
            force=True,
        )

        conversation = ConversationManager.get_conversation(
            "project_test",
            "conversation_test",
        )
        assert result.changed is True
        assert conversation.summary.startswith("## Lifecycle State")
        metadata = conversation.metadata["context_compaction"]
        assert metadata["version"] == 1
        assert metadata["covered_message_count"] == 5
        assert metadata["before_tokens"] > metadata["after_tokens"]

        append_user_message(
            "project_test",
            "conversation_test",
            "new message after summary",
        )
        assert load_conversation("project_test", "conversation_test") == [{
            "role": "user",
            "content": "new message after summary",
        }]
    finally:
        StateManager._projects_root = previous_root


class _RetryProvider:
    """Provider that reports one context overflow and then succeeds."""

    def __init__(self):
        self.config = ProviderConfig(
            provider="test",
            model="test-model",
            api_key="test",
            system_prompt="runtime prompt",
        )
        self.calls = 0

    def chat(self, messages, tools=None, temperature=None):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("context length exceeded")
        return Response(content="ok", stop_reason="stop")


class _RetryCompactor:
    """Compactor stub that enables exactly one emergency retry."""

    def __init__(self):
        self.force_values: list[bool] = []

    def prepare(self, **kwargs):
        force = bool(kwargs.get("force"))
        self.force_values.append(force)
        return CompactionResult(
            changed=force,
            action="emergency_summary" if force else "none",
            before_tokens=9000,
            after_tokens=3000 if force else 9000,
            summarized_units=2 if force else 0,
            emergency=force,
        )

    @staticmethod
    def is_context_overflow(exc: Exception) -> bool:
        return "context length exceeded" in str(exc).lower()


def test_llm_call_retries_once_after_emergency_compaction():
    """A provider context error triggers emergency compaction and one retry."""
    provider = _RetryProvider()
    compactor = _RetryCompactor()
    logs: list[str] = []

    response = call_llm_round(
        provider=provider,
        messages=[Message(role="user", content="hello")],
        tool_schemas=[],
        temperature=0.1,
        round_index=1,
        max_tool_rounds=2,
        emit=lambda *_args: None,
        info_log=lambda message, log_message=None: logs.append(message),
        warn_log=logs.append,
        error_log=logs.append,
        start_spinner=lambda: None,
        context_compactor=compactor,
    )

    assert isinstance(response, Response)
    assert response.content == "ok"
    assert provider.calls == 2
    assert compactor.force_values == [False, True]
    assert any("action=overflow_retry" in line for line in logs)
