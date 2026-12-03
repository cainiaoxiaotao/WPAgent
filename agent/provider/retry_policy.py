"""Shared retry limits for all LLM providers."""

LLM_CALL_MAX_ATTEMPTS = 6
"""Total attempts for one transient LLM request."""

LLM_CALL_RETRY_DELAYS = (2.0, 5.0, 10.0, 20.0, 30.0)
"""Backoff delays before retry attempts."""

LLM_CALL_TIMEOUT_SECONDS = 90.0
"""Upper bound for one provider HTTP request."""
