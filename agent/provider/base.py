"""AI 服务商抽象接口。

所有 AI 服务商（OpenAI、Anthropic、兼容 API 等）实现此接口。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolCall:
    """AI 发起的工具调用请求。"""
    id: str
    name: str
    input: dict


@dataclass
class Message:
    """对话消息。"""
    role: str  # "user" | "assistant" | "tool"
    content: str | list | None = None
    tool_calls: list[ToolCall] | None = None
    tool_call_id: str | None = None
    name: str | None = None
    reasoning_content: str = ""  # DeepSeek thinking mode

    def to_dict(self) -> dict:
        d: dict[str, Any] = {"role": self.role}
        # 有 tool_calls 且无文本内容时设 null，满足 OpenAI 系列 API 校验
        if self.tool_calls and not self.content:
            d["content"] = None
        else:
            d["content"] = self.content if self.content is not None else ""
        if self.reasoning_content:
            d["reasoning_content"] = self.reasoning_content
        if self.tool_calls:
            d["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.name,
                        "arguments": tc.input,
                    },
                }
                for tc in self.tool_calls
            ]
        if self.tool_call_id:
            d["tool_call_id"] = self.tool_call_id
        if self.name:
            d["name"] = self.name
        return d


@dataclass
class Response:
    """AI 回复。"""
    content: str
    tool_calls: list[ToolCall] | None = None
    stop_reason: str = ""
    reasoning_content: str = ""  # DeepSeek thinking mode
    usage: dict | None = None  # API 返回的真实 token 消耗（prompt/completion/total）


@dataclass
class ProviderConfig:
    """AI 服务商配置。"""
    provider: str = "openai"
    model: str = "gpt-4o"
    api_key: str = ""
    base_url: str = ""
    max_tokens: int = 4096
    temperature: float = 0.7
    system_prompt: str = ""
    context_window: int = 128000
    compact_trigger_ratio: float = 0.75
    compact_target_ratio: float = 0.50

    def __post_init__(self):
        if self.provider is None:
            self.provider = "openai"
        if self.model is None:
            self.model = "gpt-4o"
        if self.api_key is None:
            self.api_key = ""
        if self.base_url is None:
            self.base_url = ""
        if self.max_tokens is None:
            self.max_tokens = 4096
        if self.temperature is None:
            self.temperature = 0.7
        if self.context_window is None:
            self.context_window = 128000
        if self.compact_trigger_ratio is None:
            self.compact_trigger_ratio = 0.75
        if self.compact_target_ratio is None:
            self.compact_target_ratio = 0.50


class AIProvider(ABC):
    """AI 服务商抽象接口。"""

    def __init__(self, config: ProviderConfig):
        self.config = config
        self._init_client()

    @abstractmethod
    def _init_client(self):
        """初始化 API 客户端。"""

    @abstractmethod
    def chat(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float | None = None,
        include_system_prompt: bool = True,
    ) -> Response:
        """发送对话并获取回复。

        Args:
            messages: 历史消息
            tools: 工具定义列表（JSON schema 格式）
            temperature: 覆盖 config 中的 temperature 设置。None 表示使用 config 值。
            include_system_prompt: 是否附加 config.system_prompt。分类器等独立子任务
                应传 False，避免混入 Runtime 业务提示词。

        Returns:
            Response: AI 的回复（文字 + 可能携带工具调用）
        """


def create_provider(config: ProviderConfig) -> AIProvider:
    """工厂方法：根据配置创建对应的 AI 服务商实例。"""
    provider_name = config.provider.lower()

    if provider_name == "anthropic":
        from agent.provider.anthropic import AnthropicProvider
        return AnthropicProvider(config)
    elif provider_name == "openai":
        from agent.provider.openai import OpenAIProvider
        return OpenAIProvider(config)
    else:
        raise ValueError(f"不支持的 AI 服务商: {provider_name}")
