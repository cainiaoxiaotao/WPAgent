"""搜索 Provider 接口与实现。

设计：
  - SearchProvider(ABC) — 抽象基类
  - TavilySearchProvider — Tavily API（通过 requests 调用 HTTP API）
  - HttpSearchProvider — 通用 HTTP 搜索 API（可对接 Serper/Bing/自定义端点）

API Key 优先级：
  1. 显式传入（由工具层从配置读取后传入）
  2. 环境变量

用法：
    provider = TavilySearchProvider(api_key="...")
    results = provider.search("WRF observational nudging", max_results=5)
"""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class SearchResult:
    """搜索结果数据类。"""
    title: str
    url: str
    snippet: str = ""
    source: str = ""
    published_at: str = ""
    rank: int = 0

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "snippet": self.snippet,
            "source": self.source,
            "published_at": self.published_at,
            "rank": self.rank,
        }


class SearchProvider(ABC):
    """搜索 Provider 抽象基类。"""

    def __init__(self, api_key: str = ""):
        self._api_key = api_key or os.environ.get(self._env_key(), "")

    @abstractmethod
    def search(
        self,
        query: str,
        max_results: int = 5,
        domains: list[str] | None = None,
        recency_days: int | None = None,
    ) -> list[SearchResult]:
        """执行搜索，返回结果列表。"""
        ...

    @classmethod
    @abstractmethod
    def provider_name(cls) -> str:
        """Provider 名称标识，用于配置和日志。"""
        ...

    @classmethod
    @abstractmethod
    def _env_key(cls) -> str:
        """环境变量名。"""
        ...

    @classmethod
    def from_config(cls, config: dict) -> SearchProvider:
        """从配置字典创建 Provider 实例。

        Args:
            config: 包含 provider 类型和 api_key 的配置字典
                    {"provider": "tavily", "api_key": "..."}
        """
        name = config.get("search_provider", "tavily")
        api_key = config.get("search_api_key", "")
        timeout = config.get("timeout_seconds", 30)

        providers: dict[str, type[SearchProvider]] = {
            "tavily": TavilySearchProvider,
        }

        provider_cls = providers.get(name)
        if not provider_cls:
            # 回退使用 HTTP 通用搜索
            provider_cls = HttpSearchProvider

        return provider_cls(api_key=api_key, timeout=timeout)


# ── Tavily 实现 ────────────────────────────────────────────────────────


class TavilySearchProvider(SearchProvider):
    """Tavily API 搜索。"""

    def __init__(self, api_key: str = "", timeout: int = 30):
        super().__init__(api_key)
        self._timeout = timeout

    @classmethod
    def provider_name(cls) -> str:
        return "tavily"

    @classmethod
    def _env_key(cls) -> str:
        return "TAVILY_API_KEY"

    def search(
        self,
        query: str,
        max_results: int = 5,
        domains: list[str] | None = None,
        recency_days: int | None = None,
    ) -> list[SearchResult]:
        if not self._api_key:
            raise RuntimeError(
                f"Tavily API Key 未配置。设置环境变量 {self._env_key()} "
                "或在 user_config.yaml 中配置 web.search_api_key"
            )

        try:
            import requests
        except ImportError:
            raise RuntimeError("需要安装 requests 库: pip install requests")

        payload: dict[str, Any] = {
            "api_key": self._api_key,
            "query": query,
            "max_results": max_results,
            "search_depth": "advanced" if recency_days else "basic",
            "include_answer": False,
            "include_raw_content": False,
        }
        if domains:
            payload["include_domains"] = domains
        if recency_days:
            payload["days"] = recency_days

        resp = requests.post(
            "https://api.tavily.com/search",
            json=payload,
            timeout=self._timeout,
        )
        resp.raise_for_status()
        data = resp.json()

        results = []
        for i, r in enumerate(data.get("results", [])):
            results.append(SearchResult(
                title=r.get("title", ""),
                url=r.get("url", ""),
                snippet=r.get("content", ""),
                source="tavily",
                published_at=r.get("published_at", "") or "",
                rank=i + 1,
            ))
        return results


# ── HTTP 通用搜索 ──────────────────────────────────────────────────────


class HttpSearchProvider(SearchProvider):
    """通用 HTTP 搜索 Provider。

    支持对接兼容 OpenAI/Serper/Bing 等搜索 API。
    API 端点通过环境变量或配置指定。

    API Key 环境变量: HTTP_SEARCH_API_KEY
    API 端点环境变量: HTTP_SEARCH_URL (默认 https://api.serper.dev/search)
    """

    def __init__(self, api_key: str = "", timeout: int = 30):
        super().__init__(api_key)
        self._timeout = timeout
        self._endpoint = os.environ.get(
            "HTTP_SEARCH_URL",
            "https://api.serper.dev/search",
        )

    @classmethod
    def provider_name(cls) -> str:
        return "http"

    @classmethod
    def _env_key(cls) -> str:
        return "HTTP_SEARCH_API_KEY"

    def search(
        self,
        query: str,
        max_results: int = 5,
        domains: list[str] | None = None,
        recency_days: int | None = None,
    ) -> list[SearchResult]:
        if not self._api_key:
            raise RuntimeError(
                f"HTTP Search API Key 未配置。设置环境变量 {self._env_key()} "
                "或在 user_config.yaml 中配置 web.search_api_key"
            )

        try:
            import requests
        except ImportError:
            raise RuntimeError("需要安装 requests 库: pip install requests")

        payload: dict[str, Any] = {
            "q": query,
            "num": max_results,
        }

        headers = {
            "X-API-KEY": self._api_key,
            "Content-Type": "application/json",
        }

        resp = requests.post(
            self._endpoint,
            json=payload,
            headers=headers,
            timeout=self._timeout,
        )
        resp.raise_for_status()
        data = resp.json()

        results = []
        organic = data.get("organic", data.get("results", []))
        for i, r in enumerate(organic[:max_results]):
            results.append(SearchResult(
                title=r.get("title", ""),
                url=r.get("link", r.get("url", "")),
                snippet=r.get("snippet", r.get("content", "")),
                source="http_search",
                published_at=r.get("date", "") or "",
                rank=i + 1,
            ))
        return results
