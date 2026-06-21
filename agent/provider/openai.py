"""OpenAI (及兼容 API) AI 服务商实现。

支持 OpenAI API 以及所有兼容 OpenAI API 格式的第三方服务商
（如国内的 DeepSeek、百度千帆、阿里通义等）。
"""

from __future__ import annotations

import json
from agent.provider.base import AIProvider, Message, Response, ToolCall, ProviderConfig


class OpenAIProvider(AIProvider):
    """OpenAI / 兼容 API 适配器。"""

    def _init_client(self):
        try:
            from openai import OpenAI
        except ImportError:
            raise ImportError("请安装 openai: pip install openai")

        kwargs = {"api_key": self.config.api_key}
        if self.config.base_url:
            kwargs["base_url"] = self.config.base_url
        self.client = OpenAI(**kwargs)

    def chat(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float | None = None,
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
        if self.config.system_prompt:
            kwargs["messages"] = [
                {"role": "system", "content": self.config.system_prompt}
            ] + converted

        if tools:
            kwargs["tools"] = tools

        # 调用 API
        response = self.client.chat.completions.create(**kwargs)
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

        return Response(
            content=content,
            tool_calls=tool_calls if tool_calls else None,
            stop_reason=stop_reason,
            reasoning_content=reasoning_content,
        )
