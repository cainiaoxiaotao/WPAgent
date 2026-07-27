"""Tests for concise LLM call logging."""

from agent.provider.base import Message
from agent.runtime_core.llm_calls import _format_messages


def test_terminal_message_format_only_shows_last_three_messages():
    """Terminal formatting keeps total count but displays the latest messages."""
    messages = [
        Message(role="user", content=f"message-{index}")
        for index in range(1, 6)
    ]

    rendered = _format_messages(messages, max_messages=3)

    assert "[LLM_LOOP_Input]: count=5" in rendered
    assert "Message[1]" not in rendered
    assert "Message[2]" not in rendered
    assert "Message[3]" in rendered
    assert "Message[4]" in rendered
    assert "Message[5]" in rendered
    assert "message-1" not in rendered
    assert "message-5" in rendered


def test_full_message_format_still_contains_every_message():
    """Readable-log formatting remains complete when no limit is supplied."""
    messages = [
        Message(role="user", content=f"message-{index}")
        for index in range(1, 6)
    ]

    rendered = _format_messages(messages)

    for index in range(1, 6):
        assert f"Message[{index}]" in rendered
        assert f"message-{index}" in rendered
