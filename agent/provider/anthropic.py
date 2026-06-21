"""Anthropic (Claude) AI 服务商实现。

支持 Anthropic API 和 tool calling。
"""

from __future__ import annotations

import json
from agent.provider.base import AIProvider, Message, Response, ToolCall, ProviderConfig


class AnthropicProvider(AIProvider):
    """Claude API 适配器。"""

    def _init_client(self):
        try:
            import anthropic
        except ImportError:
            raise ImportError("请安装 anthropic: pip install anthropic")

        kwargs = {"api_key": self.config.api_key}
        if self.config.base_url:
            kwargs["base_url"] = self.config.base_url
        self.client = anthropic.Anthropic(**kwargs)

    def chat(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float | None = None,
    ) -> Response:
        # 转换消息格式
        converted = []
        for m in messages:
            converted.append(m.to_dict())

        # 构建 API 参数
        kwargs = {
            "model": self.config.model,
            "messages": converted,
            "max_tokens": self.config.max_tokens,
            "temperature": temperature if temperature is not None else self.config.temperature,
        }
        if self.config.system_prompt:
            kwargs["system"] = self.config.system_prompt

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
        response = self.client.messages.create(**kwargs)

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

        return Response(
            content=content,
            tool_calls=tool_calls if tool_calls else None,
            stop_reason=stop_reason,
        )
