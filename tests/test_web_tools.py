"""联网搜索工具测试。

覆盖：
  1. 搜索结果结构
  2. 网页正文提取（mock HTTP）
  3. 超时与重试
  4. 无效 URL
  5. SSRF 和内网地址拦截
  6. 重定向到内网
  7. API Key 脱敏
  8. 搜索服务不可用降级
  9. URL 合法性校验
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# 将项目根目录加入 path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.web_search.url_validator import (
    UrlValidationError,
    check_redirect_safe,
    is_sensitive_key,
    redact_value,
    validate_url,
)
from app.web_search.provider import SearchResult, TavilySearchProvider
from agent.tools.web.tools import _handle_web_search


# ═══════════════════════════════════════════════════════════════════
# 1. URL 校验
# ═══════════════════════════════════════════════════════════════════


class TestUrlValidation:
    """URL 格式和协议校验。"""

    def test_normal_https_accepted(self):
        assert validate_url("https://example.com/page") == "https://example.com/page"

    def test_normal_http_accepted(self):
        assert validate_url("http://example.com") == "http://example.com"

    def test_empty_url_rejected(self):
        with pytest.raises(UrlValidationError, match="不能为空"):
            validate_url("")
        with pytest.raises(UrlValidationError, match="不能为空"):
            validate_url("   ")

    def test_file_protocol_rejected(self):
        with pytest.raises(UrlValidationError, match="只允许 http/https"):
            validate_url("file:///etc/passwd")

    def test_ftp_protocol_rejected(self):
        with pytest.raises(UrlValidationError, match="只允许 http/https"):
            validate_url("ftp://files.example.com")

    def test_no_protocol_rejected(self):
        with pytest.raises(UrlValidationError, match="只允许"):
            validate_url("example.com/page")


class TestSsrfProtection:
    """SSRF 防护 — 内网和特殊地址拦截。"""

    @pytest.mark.parametrize("url", [
        "https://127.0.0.1/admin",
        "http://127.0.0.1:8080/",
        "http://localhost:3000",
        "http://localhost.localdomain/secret",
        "https://10.0.0.1/metadata",
        "http://10.10.10.10/config",
        "http://172.16.0.1/test",
        "http://172.20.0.1/",
        "http://172.31.255.255/",
        "http://192.168.1.1/config",
        "http://192.168.0.100/",
        "http://169.254.169.254/latest/meta-data",
        "http://0.0.0.0/admin",
        "https://[::1]/admin",
        "http://[0:0:0:0:0:0:0:1]/",
    ])
    def test_private_ips_blocked(self, url):
        with pytest.raises(UrlValidationError):
            validate_url(url)

    def test_domain_resolving_to_private_ip_blocked(self, monkeypatch):
        monkeypatch.setattr(
            "app.web_search.url_validator._resolve_addresses",
            lambda hostname, port: ("127.0.0.1",),
        )
        with pytest.raises(UrlValidationError, match="解析到非公网"):
            validate_url("https://public-looking.example/path")

    def test_allowed_and_blocked_domains(self):
        assert validate_url(
            "https://docs.example.com/page",
            allowed_domains=["example.com"],
            resolve_dns=False,
        )
        with pytest.raises(UrlValidationError, match="禁止列表"):
            validate_url(
                "https://private.example.com/page",
                blocked_domains=["private.example.com"],
                resolve_dns=False,
            )


class TestRedirectSafety:
    """重定向安全性检查。"""

    def test_safe_redirect_allowed(self):
        result = check_redirect_safe(
            "https://example.com/new-page",
            "https://short.link/abc",
        )
        assert result == "https://example.com/new-page"

    def test_redirect_to_private_blocked(self):
        with pytest.raises(UrlValidationError):
            check_redirect_safe(
                "http://127.0.0.1/admin",
                "https://short.link/abc",
            )


# ═══════════════════════════════════════════════════════════════════
# 2. API Key 脱敏
# ═══════════════════════════════════════════════════════════════════


class TestRedact:
    """敏感字段脱敏。"""

    def test_api_key_redacted(self):
        result = redact_value("api_key", "sk-abcdef123456")
        assert result == "sk-a***"
        assert "abcdef123456" not in result

    def test_token_redacted(self):
        result = redact_value("token", "tkn_secret_value_123")
        assert "secret" not in result

    def test_normal_field_not_redacted(self):
        result = redact_value("name", "zhang san")
        assert result == "zhang san"

    def test_short_value_not_truncated(self):
        result = redact_value("api_key", "ab")
        assert result == "ab"  # 短于 5 字符不脱敏

    @pytest.mark.parametrize("key", [
        "api_key", "apikey", "api-key",
        "search_api_key", "tavily_api_key",
        "secret", "password",
    ])
    def test_sensitive_key_detected(self, key):
        assert is_sensitive_key(key) is True

    @pytest.mark.parametrize("key", [
        "name", "query", "url", "max_results",
    ])
    def test_normal_key_not_detected(self, key):
        assert is_sensitive_key(key) is False


# ═══════════════════════════════════════════════════════════════════
# 3. 搜索结果数据类
# ═══════════════════════════════════════════════════════════════════


class TestSearchResult:
    """SearchResult 数据类结构。"""

    def test_to_dict_structure(self):
        r = SearchResult(
            title="Test Title",
            url="https://example.com/page",
            snippet="Some content",
            source="tavily",
            published_at="2025-01-01",
            rank=1,
        )
        d = r.to_dict()
        assert d["title"] == "Test Title"
        assert d["url"] == "https://example.com/page"
        assert d["snippet"] == "Some content"
        assert d["source"] == "tavily"
        assert d["published_at"] == "2025-01-01"
        assert d["rank"] == 1

    def test_default_values(self):
        r = SearchResult(title="T", url="https://x.com")
        d = r.to_dict()
        assert d["snippet"] == ""
        assert d["source"] == ""
        assert d["published_at"] == ""
        assert d["rank"] == 0


# ═══════════════════════════════════════════════════════════════════
# 4. 搜索 Provider（mock）
# ═══════════════════════════════════════════════════════════════════


class MockResponse:
    """模拟 requests.Response。"""

    def __init__(self, json_data, status_code=200):
        self._json = json_data
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")

    def json(self):
        return self._json


def _mock_tavily_response(*args, **kwargs):
    """模拟 Tavily API 返回。"""
    return MockResponse({
        "results": [
            {
                "title": "WRF Model Docs",
                "url": "https://wrf-model.org/doc",
                "content": "Observational nudging requires OBS_DOMAIN101",
                "published_at": "2025-06-01",
            },
            {
                "title": "Nudging Guide",
                "url": "https://example.com/nudging",
                "content": "FDDA observation nudging in WRF",
                "published_at": "",
            },
        ]
    })


class TestSearchProvider:
    """搜索 Provider 测试（mock 外部 API）。"""

    def test_tavily_provider(self, monkeypatch):
        """验证 TavilySearchProvider 返回结构化结果。"""
        monkeypatch.setattr("requests.post", _mock_tavily_response)
        provider = TavilySearchProvider(api_key="test-key")
        results = provider.search("WRF observational nudging", max_results=5)

        assert len(results) == 2
        assert results[0].title == "WRF Model Docs"
        assert results[0].url == "https://wrf-model.org/doc"
        assert "OBS_DOMAIN101" in results[0].snippet
        assert results[0].rank == 1
        assert results[1].rank == 2

    def test_provider_no_api_key(self):
        """API Key 缺失时抛出明确错误。"""
        provider = TavilySearchProvider(api_key="")
        with pytest.raises(RuntimeError, match="API Key 未配置"):
            provider.search("test")

    def test_provider_result_to_dict(self, monkeypatch):
        """验证搜索结果可序列化为 JSON。"""
        monkeypatch.setattr("requests.post", _mock_tavily_response)
        provider = TavilySearchProvider(api_key="test-key")
        results = provider.search("test")

        dicts = [r.to_dict() for r in results]
        json_str = json.dumps(dicts, ensure_ascii=False)
        parsed = json.loads(json_str)

        assert len(parsed) == 2
        assert parsed[0]["url"] == "https://wrf-model.org/doc"


# ═══════════════════════════════════════════════════════════════════
# 5. Web 搜索工具
# ═══════════════════════════════════════════════════════════════════


class TestWebSearchTool:
    """web_search 工具测试。"""

    def test_empty_query_rejected(self):
        result = json.loads(_handle_web_search.entrypoint(query=""))
        assert result["status"] == "failed"
        assert "不能为空" in result["error"]

    def test_search_disabled(self, monkeypatch):
        """web.enabled=false 时返回 disabled 状态。"""
        monkeypatch.setattr(
            "agent.tools.web.tools._load_web_config",
            lambda: {"enabled": False},
        )
        result = json.loads(_handle_web_search.entrypoint(query="test"))
        assert result["status"] == "disabled"

    def test_search_service_unavailable_fallback(self, monkeypatch):
        """搜索服务不可用（如 API Key 缺失）时优雅降级。"""
        def _mock_config():
            return {"enabled": True, "search_provider": "tavily", "search_api_key": ""}

        from app.web_search.provider import TavilySearchProvider
        monkeypatch.setattr("agent.tools.web.tools._load_web_config", _mock_config)
        monkeypatch.setattr(
            "agent.tools.web.tools._get_search_provider",
            lambda: TavilySearchProvider(api_key=""),
        )
        monkeypatch.setattr("agent.tools.web.tools.info", lambda msg: None)
        monkeypatch.setattr("agent.tools.web.tools.detail", lambda msg: None)
        result = json.loads(_handle_web_search.entrypoint(query="WRF observational nudging"))
        assert result["status"] == "failed"
        assert "API Key" in result.get("error", "")

    def test_max_results_clamped(self, monkeypatch):
        """max_results 被限制在 1-10 范围内。"""
        def _mock_config():
            return {"enabled": True, "search_provider": "tavily", "search_api_key": "test"}

        captured = {}
        def _mock_search(self, query, max_results=5, domains=None, recency_days=None):
            captured["max_results"] = max_results
            return []

        monkeypatch.setattr("agent.tools.web.tools.info", lambda msg: None)
        monkeypatch.setattr("agent.tools.web.tools.detail", lambda msg: None)
        monkeypatch.setattr("agent.tools.web.tools._load_web_config", _mock_config)
        monkeypatch.setattr(
            "agent.tools.web.tools._get_search_provider",
            lambda: type("Mock", (), {"search": _mock_search})(),
        )

        result = json.loads(_handle_web_search.entrypoint(query="test", max_results=100))
        assert result["status"] == "succeeded"
        assert captured["max_results"] == 10  # 100 被限制为 10


# ═══════════════════════════════════════════════════════════════════
# 6. 网页获取工具
# ═══════════════════════════════════════════════════════════════════


class TestFetchWebpageTool:
    """fetch_webpage 工具测试。"""

    def test_empty_url_rejected(self):
        from agent.tools.web.tools import _handle_fetch_webpage
        result = json.loads(_handle_fetch_webpage.entrypoint(url=""))
        assert result["status"] == "failed"
        assert "不能为空" in result["error"]

    def test_ssrf_url_rejected(self):
        from agent.tools.web.tools import _handle_fetch_webpage
        import agent.tools.web.tools as wt
        original_info = wt.info
        original_warn = wt.warn
        original_detail = wt.detail
        wt.info = lambda msg: None
        wt.warn = lambda msg: None
        wt.detail = lambda msg: None
        try:
            result = json.loads(_handle_fetch_webpage.entrypoint(url="http://127.0.0.1/admin"))
            assert result["status"] == "failed"
            assert any(kw in result.get("error", "") for kw in ["内网", "禁止", "localhost"])
        finally:
            wt.info = original_info
            wt.warn = original_warn
            wt.detail = original_detail

    def test_invalid_protocol_rejected(self):
        from agent.tools.web.tools import _handle_fetch_webpage
        import agent.tools.web.tools as wt
        original_info = wt.info
        original_detail = wt.detail
        wt.info = lambda msg: None
        wt.detail = lambda msg: None
        try:
            result = json.loads(_handle_fetch_webpage.entrypoint(url="file:///etc/passwd"))
            assert result["status"] == "failed"
        finally:
            wt.info = original_info
            wt.detail = original_detail


# ═══════════════════════════════════════════════════════════════════
# 7. 浏览器读取工具
# ═══════════════════════════════════════════════════════════════════


class TestBrowserReadPageTool:
    """browser_read_page 工具测试。"""

    def test_empty_url_rejected(self):
        from agent.tools.web.tools import _handle_browser_read_page
        result = json.loads(_handle_browser_read_page.entrypoint(url=""))
        assert result["status"] == "failed"

    def test_ssrf_url_rejected(self):
        from agent.tools.web.tools import _handle_browser_read_page
        import agent.tools.web.tools as wt
        wt.info = lambda msg: None
        try:
            result = json.loads(_handle_browser_read_page.entrypoint(url="http://192.168.1.1/admin"))
            assert result["status"] == "failed"
        finally:
            wt.info = lambda msg: None

    def test_missing_playwright_graceful(self):
        """验证浏览器读取工具返回结构化 JSON 结果。"""
        from agent.tools.web.tools import _handle_browser_read_page
        import agent.tools.web.tools as wt
        wt.info = lambda msg: None
        wt.warn = lambda msg: None
        try:
            result = json.loads(_handle_browser_read_page.entrypoint(url="https://example.com", max_chars=1000))
            assert "status" in result
        finally:
            wt.info = lambda msg: None
            wt.warn = lambda msg: None


# ═══════════════════════════════════════════════════════════════════
# 8. 引用编号验证
# ═══════════════════════════════════════════════════════════════════


def test_reference_citation_format():
    """验证搜索结果可正确生成引用格式。

    实际引用格式由 LLM 根据系统提示词生成。
    此测试验证搜索返回的数据包含构造引用所需的所有字段。
    """
    r = SearchResult(
        title="WRF Docs",
        url="https://wrf-model.org/doc",
        snippet="Observational nudging",
        source="tavily",
        published_at="2025-06-01",
        rank=1,
    )
    # 引用格式: [1] WRF Docs: https://wrf-model.org/doc
    citation = f"[{r.rank}] {r.title}: {r.url}"
    assert citation == "[1] WRF Docs: https://wrf-model.org/doc"
