"""联网搜索与网页资料获取工具。

工具:
  web_search         — 联网搜索，返回结构化结果
  fetch_webpage      — 下载并提取网页正文（普通 HTTP）
  browser_read_page  — 通过浏览器读取 JS 动态页面（Playwright）
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from agno.tools import tool
from agent.output import log_tool, info, warn, detail

# ── 配置加载 ──────────────────────────────────────────────────────────

_V4_ROOT = Path(__file__).resolve().parents[3]


def _load_web_config() -> dict:
    """从 user_config.yaml 和 / 或环境变量加载 Web 配置。"""
    import yaml
    cfg_path = _V4_ROOT / "config" / "user_config.yaml"
    try:
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        web_cfg = raw.get("web", {})
    except Exception:
        web_cfg = {}

    # 环境变量覆盖
    env_overrides = {
        "search_api_key": os.environ.get("WPAGENT_SEARCH_API_KEY")
                          or os.environ.get("TAVILY_API_KEY")
                          or os.environ.get("SERPER_API_KEY", ""),
        "enabled": os.environ.get("WPAGENT_WEB_ENABLED", ""),
    }

    for k, v in env_overrides.items():
        if v:
            if k == "enabled":
                web_cfg[k] = v.strip().lower() in {"1", "true", "yes", "on"}
            else:
                web_cfg[k] = v

    return web_cfg


def _get_search_provider():
    """延迟导入并创建搜索 Provider。"""
    from app.web_search.provider import SearchProvider
    config = _load_web_config()
    return SearchProvider.from_config(config)


# ── 工具 1: web_search ──────────────────────────────────────────────


@tool(name="web_search", show_result=True)
@log_tool("联网搜索")
def _handle_web_search(
    query: str,
    max_results: int = 5,
    domains: str = "",
    recency_days: int = 0,
) -> str:
    """搜索互联网，获取与查询相关的网页结果列表。

    当用户需要最新信息、精确事实、文档查询或本地知识库不足时使用。
    支持限定域名和时效性。

    Args:
        query: 搜索关键词
        max_results: 最大返回结果数（1-10），默认 5
        domains: 限定域名，逗号分隔（如 "wrf-model.org,github.com"）。留空不限
        recency_days: 仅返回最近 N 天的结果，0 表示不限
    """
    # info("[tool calling]: web_search")
    web_config = _load_web_config()
    if not web_config.get("enabled", True):
        return json.dumps({
            "status": "disabled",
            "message": "联网搜索功能已禁用（web.enabled=false）",
        }, ensure_ascii=False)

    if not query or not query.strip():
        return json.dumps({
            "status": "failed",
            "error": "搜索关键词不能为空",
        }, ensure_ascii=False)

    # 参数校验
    configured_max = web_config.get("max_results")
    caps = [10, max_results]
    if configured_max is not None:
        caps.append(int(configured_max))
    max_results = max(1, min(caps))
    domain_list = [d.strip() for d in domains.split(",") if d.strip()] if domains else None
    recency = recency_days if recency_days > 0 else None

    info(f"搜索: {query}")
    detail(f"max_results={max_results}, domains={domain_list}, recency_days={recency}")

    try:
        provider = _get_search_provider()
        results = provider.search(
            query=query,
            max_results=max_results,
            domains=domain_list,
            recency_days=recency,
        )
    except ImportError as e:
        return json.dumps({
            "status": "failed",
            "error": f"搜索服务依赖缺失: {e}",
        }, ensure_ascii=False)
    except RuntimeError as e:
        return json.dumps({
            "status": "failed",
            "error": str(e),
            "hint": "请检查 API Key 配置或环境变量",
        }, ensure_ascii=False)
    except Exception as e:
        warn(f"搜索失败: {e}")
        return json.dumps({
            "status": "failed",
            "error": f"搜索服务不可用: {e}",
        }, ensure_ascii=False)

    from app.web_search.url_validator import UrlValidationError, validate_url
    allowed = web_config.get("allowed_domains") or None
    blocked = web_config.get("blocked_domains") or None
    results_dicts = []
    for result in results:
        try:
            validate_url(result.url, allowed, blocked)
        except UrlValidationError:
            continue
        item = result.to_dict()
        item["citation_id"] = len(results_dicts) + 1
        results_dicts.append(item)
    info(f"搜索结果: {len(results_dicts)} 条")

    return json.dumps({
        "status": "succeeded",
        "query": query,
        "total": len(results_dicts),
        "results": results_dicts,
    }, ensure_ascii=False)


# ── 工具 2: fetch_webpage ────────────────────────────────────────────


@tool(name="fetch_webpage", show_result=True)
@log_tool("读取网页")
def _handle_fetch_webpage(url: str, max_chars: int = 20000) -> str:
    """下载网页并提取正文内容。适用于普通 HTML 页面。

    提取内容包括：标题、作者、发布日期、正文文字。
    自动去除导航栏、广告、脚本等无关内容。
    如果页面需要 JavaScript 渲染，请使用 browser_read_page。

    Args:
        url: 网页 URL（http/https）
        max_chars: 最多提取的字符数，默认 20000
    """
    # info("[tool calling]: fetch_webpage")
    if not url or not url.strip():
        return json.dumps({
            "status": "failed",
            "error": "URL 不能为空",
        }, ensure_ascii=False)

    # 参数校验
    web_config = _load_web_config()
    configured_max = int(web_config.get("max_page_chars", 20000))
    max_chars = max(1000, min(100000, configured_max, max_chars))

    info(f"获取网页: {url[:100]}")
    detail(f"max_chars={max_chars}")

    from app.web_search.page_fetcher import fetch_page
    from app.web_search.url_validator import UrlValidationError

    try:
        page = fetch_page(
            url,
            max_chars=max_chars,
            timeout=int(web_config.get("timeout_seconds", 30)),
            max_bytes=int(web_config.get("max_page_bytes", 2_000_000)),
            allowed_domains=web_config.get("allowed_domains") or None,
            blocked_domains=web_config.get("blocked_domains") or None,
        )
    except UrlValidationError as e:
        return json.dumps({
            "status": "failed",
            "error": str(e),
        }, ensure_ascii=False)
    except Exception as e:
        warn(f"获取网页失败: {e}")
        return json.dumps({
            "status": "failed",
            "error": f"获取网页失败: {e}",
        }, ensure_ascii=False)

    if page.error:
        return json.dumps({
            "status": "failed",
            "error": page.error,
            "url": url,
            "final_url": page.final_url,
            "status_code": page.status_code,
        }, ensure_ascii=False)

    info(f"成功获取: {page.final_url[:100]} ({len(page.content)} chars)")

    return json.dumps({
        "status": "succeeded",
        "url": url,
        "final_url": page.final_url,
        "status_code": page.status_code,
        "title": page.title,
        "author": page.author,
        "published_at": page.published_at,
        "content": page.content,
        "content_length": len(page.content),
        "truncated": page.truncated,
    }, ensure_ascii=False)


# ── 工具 3: browser_read_page ────────────────────────────────────────


@tool(name="browser_read_page", show_result=True)
@log_tool("浏览器读取页面")
def _handle_browser_read_page(url: str, max_chars: int = 20000) -> str:
    """通过浏览器打开 JavaScript 动态网页，等待渲染后提取可见正文。

    仅当 fetch_webpage 无法获取有效内容时使用（如 SPA、需要 JS 渲染的页面）。
    比 fetch_webpage 慢且资源消耗大。

    Args:
        url: 网页 URL（http/https）
        max_chars: 最多提取的字符数，默认 20000
    """
    # info("[tool calling]: browser_read_page")
    if not url or not url.strip():
        return json.dumps({
            "status": "failed",
            "error": "URL 不能为空",
        }, ensure_ascii=False)

    # 参数校验
    web_config = _load_web_config()
    configured_max = int(web_config.get("max_page_chars", 20000))
    max_chars = max(1000, min(100000, configured_max, max_chars))

    info(f"浏览器读取: {url[:100]}")

    # URL 校验
    from app.web_search.url_validator import validate_url
    try:
        allowed = web_config.get("allowed_domains") or None
        blocked = web_config.get("blocked_domains") or None
        validate_url(url, allowed, blocked)
    except ValueError as e:
        return json.dumps({
            "status": "failed",
            "error": str(e),
        }, ensure_ascii=False)

    # Playwright 抓取
    try:
        from bs4 import BeautifulSoup
        from playwright.sync_api import sync_playwright
    except ImportError:
        return json.dumps({
            "status": "failed",
            "error": "需要安装 playwright: pip install playwright && playwright install chromium",
        }, ensure_ascii=False)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
            )
            page = context.new_page()
            timeout_ms = int(web_config.get("timeout_seconds", 30)) * 1000
            page.set_default_timeout(timeout_ms)

            def _guard_request(route):
                request_url = route.request.url
                if request_url.startswith(("data:", "blob:", "about:")):
                    route.continue_()
                    return
                try:
                    validate_url(request_url, allowed, blocked)
                    route.continue_()
                except ValueError:
                    route.abort()

            context.route("**/*", _guard_request)

            try:
                page.goto(url, wait_until="networkidle", timeout=timeout_ms)
            except Exception as e:
                try:
                    page.goto(url, wait_until="load", timeout=15000)
                except Exception as e2:
                    browser.close()
                    return json.dumps({
                        "status": "failed",
                        "error": f"页面加载失败: {e2}",
                        "url": url,
                    }, ensure_ascii=False)

            final_url = page.url
            validate_url(final_url, allowed, blocked)
            html = page.content()
            title = page.title()
            browser.close()

        # 提取正文
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup.find_all(["script", "style", "nav", "footer",
                                   "header", "aside", "noscript", "iframe"]):
            tag.decompose()

        for tag in soup.find_all(["div", "section"]):
            cls = " ".join(tag.get("class", []))
            if any(n in cls.lower() for n in ["sidebar", "nav", "footer",
                                                "header", "menu", "ad-",
                                                "cookie", "popup"]):
                tag.decompose()

        body = soup.find("body")
        text = body.get_text(separator="\n", strip=True) if body else ""
        truncated = len(text) > max_chars
        text = text[:max_chars]

        info(f"浏览器读取成功: {final_url} ({len(text)} chars)")

        return json.dumps({
            "status": "succeeded",
            "url": url,
            "final_url": final_url,
            "title": title or "",
            "content": text,
            "content_length": len(text),
            "truncated": truncated,
        }, ensure_ascii=False)

    except ImportError:
        return json.dumps({
            "status": "failed",
            "error": "playwright 未安装: pip install playwright && playwright install chromium",
        }, ensure_ascii=False)
    except Exception as e:
        warn(f"浏览器读取失败: {e}")
        return json.dumps({
            "status": "failed",
            "error": f"浏览器读取失败: {e}",
            "url": url,
        }, ensure_ascii=False)


# ── 导出 ──────────────────────────────────────────────────────────────

WEB_TOOLS = [
    _handle_web_search,
    _handle_fetch_webpage,
    _handle_browser_read_page,
]
