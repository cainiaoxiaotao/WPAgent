"""User-visible errors raised by LLM providers."""

from __future__ import annotations


class LLMServiceError(RuntimeError):
    """An LLM request failed and the current AgentRun cannot continue safely."""

    def __init__(
        self,
        user_message: str,
        *,
        error_kind: str = "api_error",
        retryable: bool = False,
    ) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.error_kind = error_kind
        self.retryable = retryable


def user_visible_agent_error(exc: Exception) -> str:
    """Return a stable message that can be persisted in Conversation history."""
    if isinstance(exc, LLMServiceError):
        return exc.user_message
    return f"AgentRun 执行失败：{exc.__class__.__name__}: {exc}"
