"""OpenAI (及兼容 API) AI 服务商实现。

支持 OpenAI API 以及所有兼容 OpenAI API 格式的第三方服务商
（如国内的 DeepSeek、百度千帆、阿里通义等）。
"""

from __future__ import annotations

import json
import time

import openai

from agent.output import info
from agent.provider.base import AIProvider, Message, Response, ToolCall, ProviderConfig
from agent.provider.errors import LLMServiceError
from agent.provider.retry_policy import (
    LLM_CALL_MAX_ATTEMPTS,
    LLM_CALL_RETRY_DELAYS,
    LLM_CALL_TIMEOUT_SECONDS,
)


class OpenAIProvider(AIProvider):
    """OpenAI / 兼容 API 适配器。"""

    def _init_client(self):
        try:
            from openai import OpenAI
        except ImportError:
            raise ImportError("请安装 openai: pip install openai")

        kwargs = {
            "api_key": self.config.api_key,
            # Disable the SDK's hidden retries so WPAgent owns retry timing,
            # logging, and the final AgentRun status.
            "max_retries": 0,
            "timeout": LLM_CALL_TIMEOUT_SECONDS,
        }
        if self.config.base_url:
            kwargs["base_url"] = self.config.base_url
        self.client = OpenAI(**kwargs)

    # 判断一次 API 异常是否适合原样重试。
    @staticmethod
    def _is_transient_error(exc: Exception) -> bool:
        if isinstance(
            exc,
            (
                openai.APIConnectionError,
                openai.APITimeoutError,
                openai.InternalServerError,
            ),
        ):
            return True
        if isinstance(exc, openai.RateLimitError):
            lowered = str(exc).lower()
            return "insufficient_quota" not in lowered and "insufficient balance" not in lowered
        if isinstance(exc, openai.APIStatusError):
            return int(getattr(exc, "status_code", 0) or 0) >= 500
        return False

    # 把 SDK 异常转换成适合保存到 Conversation 的稳定错误信息。
    @staticmethod
    def _service_error(exc: Exception, attempts: int) -> LLMServiceError:
        if isinstance(exc, openai.APIConnectionError):
            return LLMServiceError(
                f"LLM API 连接失败，已自动尝试 {attempts} 次。"
                "当前工作进度已保留，请在网络恢复后输入“继续”。",
                error_kind="connection",
                retryable=True,
            )
        if isinstance(exc, openai.APITimeoutError):
            return LLMServiceError(
                f"LLM API 响应超时，已自动尝试 {attempts} 次。"
                "当前工作进度已保留，请稍后输入“继续”。",
                error_kind="timeout",
                retryable=True,
            )
        if isinstance(exc, openai.RateLimitError):
            return LLMServiceError(
                "LLM API 当前受到频率或额度限制。当前工作进度已保留，"
                "请检查账户额度或稍后输入“继续”。",
                error_kind="rate_limit",
                retryable=OpenAIProvider._is_transient_error(exc),
            )
        if isinstance(exc, openai.APIStatusError):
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

    # 执行一次 OpenAI-compatible 请求，对连接、超时、限流和 5xx 做限次重试。
    def _create_completion(self, **kwargs):
        started_at = time.monotonic()
        last_error: Exception | None = None
        for attempt in range(1, LLM_CALL_MAX_ATTEMPTS + 1):
            try:
                return self.client.chat.completions.create(**kwargs)
            except Exception as exc:
                last_error = exc
                transient = self._is_transient_error(exc)
                if not transient or attempt >= LLM_CALL_MAX_ATTEMPTS:
                    raise self._service_error(exc, attempt) from exc

                delay = LLM_CALL_RETRY_DELAYS[attempt - 1]
                info(
                    "[RETRY] operation=llm_call "
                    "provider=openai_compatible "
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
        for m in messages:
            d = m.to_dict()
            # 处理 tool_calls 中的 arguments (OpenAI 要求 string)
            if "tool_calls" in d:
                for tc in d["tool_calls"]:
                    if isinstance(tc["function"]["arguments"], dict):
                        tc["function"]["arguments"] = json.dumps(tc["function"]["arguments"])
            converted.append(d)

        # 构建 API 参数
        kwargs = {
            "model": self.config.model,
            "messages": converted,
            "max_tokens": self.config.max_tokens,
            "temperature": temperature if temperature is not None else self.config.temperature,
        }
        if include_system_prompt and self.config.system_prompt:
            kwargs["messages"] = [
                {"role": "system", "content": self.config.system_prompt}
            ] + converted

        if tools:
            kwargs["tools"] = tools

        # 调用 API
        response = self._create_completion(**kwargs)
        choice = response.choices[0]

        # 解析回复
        content = choice.message.content or ""
        tool_calls: list[ToolCall] | None = None
        reasoning_content = getattr(choice.message, "reasoning_content", None) or ""

        if choice.message.tool_calls:
            tool_calls = []
            for tc in choice.message.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except json.JSONDecodeError:
                    args = {"raw": tc.function.arguments}
                tool_calls.append(ToolCall(
                    id=tc.id,
                    name=tc.function.name,
                    input=args,
                ))

        stop_reason = choice.finish_reason or ""

        # OpenAI 兼容 API 在响应对象上返回 usage；部分服务商可能不提供。
        usage: dict | None = None
        raw_usage = getattr(response, "usage", None)
        if raw_usage is not None:
            usage = {
                "prompt_tokens": getattr(raw_usage, "prompt_tokens", None),
                "completion_tokens": getattr(raw_usage, "completion_tokens", None),
                "total_tokens": getattr(raw_usage, "total_tokens", None),
            }

        return Response(
            content=content,
            tool_calls=tool_calls if tool_calls else None,
            stop_reason=stop_reason,
            reasoning_content=reasoning_content,
            usage=usage,
        )
