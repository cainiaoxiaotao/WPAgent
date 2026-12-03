"""Anthropic (Claude) AI 服务商实现。

支持 Anthropic API 和 tool calling。
"""

from __future__ import annotations

import json
import time

from agent.output import info
from agent.provider.base import AIProvider, Message, Response, ToolCall, ProviderConfig
from agent.provider.errors import LLMServiceError
from agent.provider.retry_policy import (
    LLM_CALL_MAX_ATTEMPTS,
    LLM_CALL_RETRY_DELAYS,
    LLM_CALL_TIMEOUT_SECONDS,
)


class AnthropicProvider(AIProvider):
    """Claude API 适配器。"""

    def _init_client(self):
        try:
            import anthropic
        except ImportError:
            raise ImportError("请安装 anthropic: pip install anthropic")

        kwargs = {
            "api_key": self.config.api_key,
            "max_retries": 0,
            "timeout": LLM_CALL_TIMEOUT_SECONDS,
        }
        if self.config.base_url:
            kwargs["base_url"] = self.config.base_url
        self.client = anthropic.Anthropic(**kwargs)

    @staticmethod
    def _is_transient_error(exc: Exception) -> bool:
        """Return whether the Anthropic request can be retried unchanged."""
        import anthropic

        if isinstance(
            exc,
            (
                anthropic.APIConnectionError,
                anthropic.APITimeoutError,
                anthropic.InternalServerError,
            ),
        ):
            return True
        if isinstance(exc, anthropic.RateLimitError):
            lowered = str(exc).lower()
            return (
                "insufficient_quota" not in lowered
                and "insufficient balance" not in lowered
            )
        if isinstance(exc, anthropic.APIStatusError):
            return int(getattr(exc, "status_code", 0) or 0) >= 500
        return False

    @staticmethod
    def _service_error(exc: Exception, attempts: int) -> LLMServiceError:
        """Convert Anthropic SDK errors into WPAgent provider errors."""
        import anthropic

        if isinstance(exc, anthropic.APIConnectionError):
            return LLMServiceError(
                f"LLM API 连接失败，已自动尝试 {attempts} 次。"
                "当前工作进度已保留，请在网络恢复后输入“继续”。",
                error_kind="connection",
                retryable=True,
            )
        if isinstance(exc, anthropic.APITimeoutError):
            return LLMServiceError(
                f"LLM API 响应超时，已自动尝试 {attempts} 次。"
                "当前工作进度已保留，请稍后输入“继续”。",
                error_kind="timeout",
                retryable=True,
            )
        if isinstance(exc, anthropic.RateLimitError):
            return LLMServiceError(
                "LLM API 当前受到频率或额度限制。当前工作进度已保留，"
                "请检查账户额度或稍后输入“继续”。",
                error_kind="rate_limit",
                retryable=AnthropicProvider._is_transient_error(exc),
            )
        if isinstance(exc, anthropic.APIStatusError):
            status_code = int(getattr(exc, "status_code", 0) or 0)
            return LLMServiceError(
                f"LLM API 返回错误状态 {status_code or 'unknown'}。"
                "当前工作进度已保留，请检查服务状态或账户配置后继续。",
                error_kind="api_status",
                retryable=status_code >= 500,
            )
        return LLMServiceError(
            f"LLM 调用失败：{exc.__class__.__name__}: {exc}",
            error_kind="api_error",
            retryable=False,
        )

    def _create_message(self, **kwargs):
        """Create one message with explicit, observable transient retries."""
        started_at = time.monotonic()
        last_error: Exception | None = None
        for attempt in range(1, LLM_CALL_MAX_ATTEMPTS + 1):
            try:
                return self.client.messages.create(**kwargs)
            except Exception as exc:
                last_error = exc
                transient = self._is_transient_error(exc)
                if not transient or attempt >= LLM_CALL_MAX_ATTEMPTS:
                    raise self._service_error(exc, attempt) from exc

                delay = LLM_CALL_RETRY_DELAYS[attempt - 1]
                info(
                    "[RETRY] operation=llm_call "
                    "provider=anthropic "
                    f"reason={exc.__class__.__name__} "
                    f"attempt={attempt + 1}/{LLM_CALL_MAX_ATTEMPTS} "
                    f"delay={delay:.1f}s "
                    f"elapsed={time.monotonic() - started_at:.1f}s"
                )
                time.sleep(delay)

        raise self._service_error(
            last_error or RuntimeError("unknown LLM error"),
            LLM_CALL_MAX_ATTEMPTS,
        )

    def chat(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float | None = None,
        include_system_prompt: bool = True,
    ) -> Response:
        # 转换消息格式
        converted = []
        system_parts: list[str] = []
        if include_system_prompt and self.config.system_prompt:
            system_parts.append(self.config.system_prompt)
        for m in messages:
            if m.role == "system":
                if m.content:
                    system_parts.append(str(m.content))
                continue
            converted.append(m.to_dict())

        # 构建 API 参数
        kwargs = {
            "model": self.config.model,
            "messages": converted,
            "max_tokens": self.config.max_tokens,
            "temperature": temperature if temperature is not None else self.config.temperature,
        }
        if system_parts:
            kwargs["system"] = "\n\n".join(system_parts)

        # 转换工具格式（从 OpenAI 兼容格式 → Anthropic 格式）
        if tools:
            claude_tools = []
            for t in tools:
                func = t.get("function", t)  # 兼容 {"function": {...}} 和扁平格式
                claude_tools.append({
                    "name": func["name"],
                    "description": func.get("description", ""),
                    "input_schema": func.get("parameters", func.get("input_schema", {})),
                })
            kwargs["tools"] = claude_tools

        # 调用 API
        response = self._create_message(**kwargs)

        # 解析回复
        content = ""
        tool_calls: list[ToolCall] | None = None

        for block in response.content:
            if block.type == "text":
                content += block.text
            elif block.type == "tool_use":
                if tool_calls is None:
                    tool_calls = []
                tool_calls.append(ToolCall(
                    id=block.id,
                    name=block.name,
                    input=block.input if isinstance(block.input, dict)
                    else json.loads(block.input),
                ))

        stop_reason = response.stop_reason or ""

        usage: dict | None = None
        raw_usage = getattr(response, "usage", None)
        if raw_usage is not None:
            input_tokens = getattr(raw_usage, "input_tokens", None)
            output_tokens = getattr(raw_usage, "output_tokens", None)
            usage = {
                "prompt_tokens": input_tokens,
                "completion_tokens": output_tokens,
                "total_tokens": (
                    input_tokens + output_tokens
                    if isinstance(input_tokens, int)
                    and isinstance(output_tokens, int)
                    else None
                ),
            }

        return Response(
            content=content,
            tool_calls=tool_calls if tool_calls else None,
            stop_reason=stop_reason,
            usage=usage,
        )
