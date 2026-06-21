"""URL 知识摄取 — 包装现有 page_fetcher 和 browser_read_page。"""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from app.knowledge_ingestion.classifier import classify_content

logger = logging.getLogger(__name__)


def ingest_url(url: str, max_chars: int = 50_000) -> dict:
    """从 URL 提取内容供知识库使用。

    优先使用 HTTP 抓取 (fetch_page)，若提取内容过少则尝试浏览器渲染。

    Returns:
        {"status": "succeeded", "title": ..., "content": ..., "source_url": ..., ...}
        或 {"status": "failed", "error": ...}
    """
    if not url or not url.strip():
        return {"status": "failed", "error": "URL 不能为空"}

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return {"status": "failed", "error": f"不支持的协议: {parsed.scheme}"}

    # 1. HTTP 抓取
    logger.info("URL 摄取: %s", url)
    page = _fetch_via_http(url, max_chars)
    if page["status"] == "succeeded":
        content = page["content"]
        # 如果内容太少，尝试浏览器渲染
        if len(content) < 200:
            logger.info("HTTP 提取内容过少 (%d chars)，尝试浏览器渲染", len(content))
            browser = _fetch_via_browser(url, max_chars)
            if browser["status"] == "succeeded" and len(browser.get("content", "")) > len(content):
                page = browser
    elif page.get("status_code") and 400 <= page["status_code"] < 500:
        # 4xx 错误不重试浏览器
        return page

    if page["status"] != "succeeded":
        # 回退到浏览器
        logger.info("HTTP 失败，尝试浏览器渲染: %s", page.get("error"))
        browser = _fetch_via_browser(url, max_chars)
        if browser["status"] == "succeeded":
            page = browser
        else:
            return page

    return {
        "status": "succeeded",
        "title": page.get("title", ""),
        "content": page.get("content", ""),
        "source_url": url,
        "content_length": len(page.get("content", "")),
        "truncated": page.get("truncated", False),
    }


def _fetch_via_http(url: str, max_chars: int) -> dict:
    """通过 HTTP 抓取页面。"""
    try:
        from app.web_search.page_fetcher import fetch_page

        result = fetch_page(url, max_chars=max_chars, timeout=30)
        if result.error:
            return {"status": "failed", "error": result.error, "status_code": result.status_code}
        return {
            "status": "succeeded",
            "title": result.title or "",
            "content": result.content or "",
            "truncated": result.truncated,
        }
    except ImportError:
        return {"status": "failed", "error": "page_fetcher 不可用"}
    except Exception as e:
        return {"status": "failed", "error": str(e)}


def _fetch_via_browser(url: str, max_chars: int) -> dict:
    """通过 Playwright 浏览器渲染抓取。"""
    try:
        from bs4 import BeautifulSoup
        from playwright.sync_api import sync_playwright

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
            page.set_default_timeout(30000)
            try:
                page.goto(url, wait_until="networkidle", timeout=30000)
            except Exception:
                try:
                    page.goto(url, wait_until="load", timeout=15000)
                except Exception as e:
                    browser.close()
                    return {"status": "failed", "error": f"浏览器加载失败: {e}"}

            title = page.title()
            html = page.content()
            browser.close()

        soup = BeautifulSoup(html, "html.parser")
        for tag in soup.find_all(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        body = soup.find("body")
        text = body.get_text(separator="\n", strip=True) if body else ""
        truncated = len(text) > max_chars
        text = text[:max_chars]

        return {
            "status": "succeeded",
            "title": title or "",
            "content": text,
            "truncated": truncated,
        }

    except ImportError:
        return {"status": "failed", "error": "playwright 未安装"}
    except Exception as e:
        return {"status": "failed", "error": f"浏览器渲染失败: {e}"}
