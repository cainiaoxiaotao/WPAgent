"""LLM retry, failure propagation, and empty-final-response tests."""

from __future__ import annotations

import httpx
import openai
import anthropic
import pytest

from agent.provider.base import Message, Response
from agent.provider.errors import LLMServiceError
from agent.provider.openai import OpenAIProvider
from agent.provider.anthropic import AnthropicProvider
from agent.runtime_core.final_responses import handle_final_response
from agent.runtime_core.llm_calls import call_llm_round
from agent.services.agent_run_service import build_agent_run_runner
from app.common.agent_run import AgentRunManager
from app.common.conversation import ConversationManager
from app.common.message import MessageManager
from app.common.project import ProjectManager
from app.common.state import StateManager


class _CompletionEndpoint:
    """Return configured outcomes in order."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def create(self, **_kwargs):
        outcome = self.outcomes[self.calls]
        self.calls += 1
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class _FakeClient:
    """Expose the same nested endpoint shape as the OpenAI client."""

    def __init__(self, outcomes):
        endpoint = _CompletionEndpoint(outcomes)
        self.endpoint = endpoint
        self.chat = type("_Chat", (), {"completions": endpoint})()


def _connection_error() -> openai.APIConnectionError:
    request = httpx.Request("POST", "https://example.invalid/v1/chat/completions")
    return openai.APIConnectionError(request=request)


def _anthropic_connection_error() -> anthropic.APIConnectionError:
    request = httpx.Request("POST", "https://example.invalid/v1/messages")
    return anthropic.APIConnectionError(request=request)


def test_openai_provider_retries_transient_connection_errors(monkeypatch):
    """A transient connection failure is retried without ending the AgentRun."""
    provider = object.__new__(OpenAIProvider)
    expected = object()
    provider.client = _FakeClient([
        _connection_error(),
        _connection_error(),
        expected,
    ])
    delays: list[float] = []
    monkeypatch.setattr("agent.provider.openai.time.sleep", delays.append)
    monkeypatch.setattr("agent.provider.openai.info", lambda *_args, **_kwargs: None)

    result = provider._create_completion(model="test", messages=[])

    assert result is expected
    assert provider.client.endpoint.calls == 3
    assert delays == [2.0, 5.0]


def test_openai_provider_raises_service_error_after_retry_exhaustion(monkeypatch):
    """Retry exhaustion becomes an explicit resumable LLM service error."""
    provider = object.__new__(OpenAIProvider)
    provider.client = _FakeClient([_connection_error() for _ in range(6)])
    monkeypatch.setattr("agent.provider.openai.time.sleep", lambda _delay: None)
    monkeypatch.setattr("agent.provider.openai.info", lambda *_args, **_kwargs: None)

    with pytest.raises(LLMServiceError) as raised:
        provider._create_completion(model="test", messages=[])

    assert raised.value.error_kind == "connection"
    assert raised.value.retryable is True
    assert "已自动尝试 6 次" in raised.value.user_message
    assert provider.client.endpoint.calls == 6


def test_anthropic_provider_retries_transient_connection_errors(monkeypatch):
    """Anthropic uses the same explicit retry contract as OpenAI-compatible APIs."""
    provider = object.__new__(AnthropicProvider)
    expected = object()
    provider.client = type(
        "_AnthropicClient",
        (),
        {
            "messages": _CompletionEndpoint([
                _anthropic_connection_error(),
                _anthropic_connection_error(),
                expected,
            ])
        },
    )()
    delays: list[float] = []
    monkeypatch.setattr("agent.provider.anthropic.time.sleep", delays.append)
    monkeypatch.setattr("agent.provider.anthropic.info", lambda *_args, **_kwargs: None)

    result = provider._create_message(model="test", messages=[])

    assert result is expected
    assert provider.client.messages.calls == 3
    assert delays == [2.0, 5.0]


def test_anthropic_provider_raises_service_error_after_retry_exhaustion(monkeypatch):
    """Anthropic retry exhaustion preserves the resumable connection category."""
    provider = object.__new__(AnthropicProvider)
    provider.client = type(
        "_AnthropicClient",
        (),
        {
            "messages": _CompletionEndpoint([
                _anthropic_connection_error() for _ in range(6)
            ])
        },
    )()
    monkeypatch.setattr("agent.provider.anthropic.time.sleep", lambda _delay: None)
    monkeypatch.setattr("agent.provider.anthropic.info", lambda *_args, **_kwargs: None)

    with pytest.raises(LLMServiceError) as raised:
        provider._create_message(model="test", messages=[])

    assert raised.value.error_kind == "connection"
    assert raised.value.retryable is True
    assert "已自动尝试 6 次" in raised.value.user_message
    assert provider.client.messages.calls == 6


def test_anthropic_provider_separates_system_messages():
    """Anthropic receives classifier instructions through its system field."""
    captured: dict = {}

    class _MessagesEndpoint:
        @staticmethod
        def create(**kwargs):
            captured.update(kwargs)
            return type(
                "_Response",
                (),
                {
                    "content": [
                        type("_Text", (), {"type": "text", "text": "ok"})()
                    ],
                    "stop_reason": "end_turn",
                    "usage": None,
                },
            )()

    provider = object.__new__(AnthropicProvider)
    provider.config = type(
        "_Config",
        (),
        {
            "model": "test",
            "max_tokens": 100,
            "temperature": 0,
            "system_prompt": "runtime prompt",
        },
    )()
    provider.client = type(
        "_AnthropicClient",
        (),
        {"messages": _MessagesEndpoint()},
    )()

    response = provider.chat(
        [
            Message(role="system", content="classifier prompt"),
            Message(role="user", content="classify this"),
        ],
        include_system_prompt=False,
    )

    assert response.content == "ok"
    assert captured["system"] == "classifier prompt"
    assert [item["role"] for item in captured["messages"]] == ["user"]


def test_llm_round_propagates_service_error_instead_of_returning_normal_text():
    """A provider outage must not be mistaken for a completed assistant reply."""

    class _Provider:
        config = type("_Config", (), {
            "model": "test",
            "system_prompt": "",
        })()

        @staticmethod
        def chat(**_kwargs):
            raise LLMServiceError(
                "service unavailable",
                error_kind="connection",
                retryable=True,
            )

    with pytest.raises(LLMServiceError):
        call_llm_round(
            provider=_Provider(),
            messages=[Message(role="user", content="continue")],
            tool_schemas=[],
            temperature=0.1,
            round_index=1,
            max_tool_rounds=2,
            emit=lambda *_args: None,
            info_log=lambda *_args, **_kwargs: None,
            warn_log=lambda *_args: None,
            error_log=lambda *_args: None,
            start_spinner=lambda: None,
        )


def test_empty_final_response_requests_one_retry():
    """An empty stop response injects a correction instead of ending the run."""
    messages = [
        Message(role="user", content="continue"),
        Message(role="assistant", content=""),
    ]

    content, text_retries, empty_retries = handle_final_response(
        response=Response(content="", stop_reason="stop"),
        messages=messages,
        text_tool_retries=0,
        empty_final_retries=0,
        emit=lambda *_args: None,
        warn_log=lambda *_args: None,
        debug_log=lambda *_args: None,
    )

    assert content is None
    assert text_retries == 0
    assert empty_retries == 1
    assert messages[-1].role == "system"
    assert "非空的最终回复" in str(messages[-1].content)


def test_second_empty_final_response_uses_nonempty_fallback():
    """A repeated empty stop response still produces persistable text."""
    messages = [
        Message(role="system", content="produce a final response"),
        Message(role="assistant", content=""),
    ]

    content, text_retries, empty_retries = handle_final_response(
        response=Response(content="", stop_reason="stop"),
        messages=messages,
        text_tool_retries=0,
        empty_final_retries=1,
        emit=lambda *_args: None,
        warn_log=lambda *_args: None,
        debug_log=lambda *_args: None,
    )

    assert content
    assert text_retries == 0
    assert empty_retries == 0
    assert messages[-1].content == content


def test_agent_run_service_persists_resumable_llm_failure(tmp_path, monkeypatch):
    """An exhausted outage is visible, persisted, and returned as failed."""
    monkeypatch.setattr(StateManager, "_projects_root", tmp_path / "projects")
    ProjectManager.create_project("project_retry")
    ConversationManager.create_conversation("project_retry", "conversation_retry")
    AgentRunManager.create_agent_run(
        "project_retry",
        "conversation_retry",
        "arun_retry",
    )

    class _FailingAgent:
        _event_callback = None
        _confirm_callback = None

        @staticmethod
        def interrupt():
            return None

        @staticmethod
        def run(*_args, **_kwargs):
            raise LLMServiceError(
                "LLM unavailable; continue later.",
                error_kind="connection",
                retryable=True,
            )

    monkeypatch.setattr(
        "agent.services.agent_run_service.get_agent",
        lambda: _FailingAgent(),
    )
    monkeypatch.setattr(
        "agent.output.bind_agent_run_log",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        "agent.output.unbind_agent_run_log",
        lambda *_args, **_kwargs: None,
    )

    runner = build_agent_run_runner(
        "continue",
        "project_retry",
        "conversation_retry",
        "arun_retry",
    )
    events: list[dict] = []
    result = runner(events.append, lambda _callback: None)
    messages = MessageManager.list_messages(
        "project_retry",
        "conversation_retry",
    )

    assert result["status"] == "failed"
    assert [message.role for message in messages] == ["user", "assistant"]
    assert messages[-1].content == "LLM unavailable; continue later."
    assert events[-1]["type"] == "error"
    assert events[-1]["data"]["retryable"] is True
