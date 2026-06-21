"""网页正文提取服务。

功能：
  - HTTP 下载网页（requests）
  - 提取标题、正文、元数据
  - 去除导航栏/广告/脚本
  - 超时和大小限制
  - SSRF 防护（调用 url_validator）
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

from app.web_search.url_validator import validate_url, check_redirect_safe


@dataclass
class PageResult:
    """网页提取结果。"""
    url: str
    final_url: str
    status_code: int = 0
    title: str = ""
    author: str = ""
    published_at: str = ""
    content: str = ""
    truncated: bool = False
    error: str = ""


def fetch_page(
    url: str,
    max_chars: int = 20000,
    timeout: int = 30,
    max_bytes: int = 2_000_000,
    allowed_domains: list[str] | None = None,
    blocked_domains: list[str] | None = None,
) -> PageResult:
    """下载并提取网页正文。

    Args:
        url: 目标 URL
        max_chars: 正文最大字符数
        timeout: 请求超时（秒）

    Returns:
        PageResult: 提取结果
    """
    result = PageResult(url=url, final_url=url)

    try:
        url = validate_url(url, allowed_domains, blocked_domains)
    except ValueError as e:
        result.error = str(e)
        return result

    try:
        import requests
    except ImportError:
        result.error = "需要安装 requests 库"
        return result

    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    })

    try:
        current_url = url
        resp = None
        for _ in range(6):
            resp = session.get(
                current_url,
                timeout=timeout,
                allow_redirects=False,
                stream=True,
            )
            if resp.is_redirect or resp.is_permanent_redirect:
                location = resp.headers.get("Location", "")
                if not location:
                    raise requests.exceptions.RequestException("重定向响应缺少 Location")
                next_url = urljoin(current_url, location)
                check_redirect_safe(next_url, url, allowed_domains, blocked_domains)
                resp.close()
                current_url = next_url
                continue
            break
        else:
            raise requests.exceptions.TooManyRedirects("重定向次数超过 5 次")

        if resp is None:
            raise requests.exceptions.RequestException("未收到 HTTP 响应")
        result.status_code = resp.status_code
        result.final_url = current_url

        resp.raise_for_status()
        content_type = (resp.headers.get("Content-Type") or "").lower()
        if content_type and not any(kind in content_type for kind in ("text/", "html", "xml", "json")):
            result.error = f"不支持的内容类型: {content_type}"
            resp.close()
            return result

        chunks = []
        received = 0
        for chunk in resp.iter_content(chunk_size=65536):
            if not chunk:
                continue
            received += len(chunk)
            if received > max_bytes:
                result.error = f"页面响应超过大小限制 ({max_bytes} bytes)"
                resp.close()
                return result
            chunks.append(chunk)
        body = b"".join(chunks)
        encoding = resp.encoding or "utf-8"
        try:
            raw = body.decode(encoding, errors="replace")
        except (LookupError, UnicodeDecodeError):
            raw = body.decode("utf-8", errors="replace")
        resp.close()

    except requests.exceptions.Timeout:
        result.error = f"请求超时 (>{timeout}s)"
        return result
    except requests.exceptions.ConnectionError as e:
        result.error = f"连接失败: {e}"
        return result
    except requests.exceptions.RequestException as e:
        result.error = f"请求失败: {e}"
        return result
    except ValueError as e:
        result.error = str(e)
        return result

    # 提取正文
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        # 回退：简单文本提取
        result.content = _simple_extract(raw, max_chars)
        result.truncated = len(result.content) >= max_chars
        return result

    soup = BeautifulSoup(raw, "html.parser")

    # 提取标题
    result.title = _extract_title(soup)

    # 提取作者
    result.author = _extract_author(soup)

    # 提取发布时间
    result.published_at = _extract_publish_date(soup)

    # 提取正文
    result.content = _extract_content(soup, max_chars)
    result.truncated = len(result.content) >= max_chars

    return result


# ── 内部提取函数 ──────────────────────────────────────────────────────


def _extract_title(soup: Any) -> str:
    """提取页面标题。"""
    # Open Graph 标题
    og = soup.find("meta", property="og:title")
    if og and og.get("content"):
        return og["content"].strip()
    # Twitter 标题
    tw = soup.find("meta", attrs={"name": "twitter:title"})
    if tw and tw.get("content"):
        return tw["content"].strip()
    # HTML title
    if soup.title and soup.title.string:
        return soup.title.string.strip()
    # H1
    h1 = soup.find("h1")
    if h1:
        return h1.get_text(strip=True)
    return ""


def _extract_author(soup: Any) -> str:
    """提取作者。"""
    for meta in soup.find_all("meta"):
        name = (meta.get("name") or "").lower()
        prop = (meta.get("property") or "").lower()
        if name == "author" or prop == "article:author":
            content = meta.get("content", "")
            if content:
                return content.strip()
    return ""


def _extract_publish_date(soup: Any) -> str:
    """提取发布时间。"""
    for meta in soup.find_all("meta"):
        prop = (meta.get("property") or "").lower()
        name = (meta.get("name") or "").lower()
        if prop == "article:published_time" or name in ("date", "pubdate", "publishdate"):
            content = meta.get("content", "")
            if content:
                return content.strip()
    return ""


def _extract_content(soup: Any, max_chars: int) -> str:
    """提取主要正文内容。"""
    # 移除无用元素
    for tag in soup.find_all(["script", "style", "nav", "footer", "header",
                               "aside", "noscript", "iframe", "form",
                               "svg", "canvas"]):
        tag.decompose()

    # 移除非内容 class 的 div/section
    noise_classes = [
        "sidebar", "nav", "footer", "header", "menu",
        "advertisement", "ad-", "banner", "cookie", "popup",
        "comment", "social", "share", "related",
    ]

    for tag in soup.find_all(["div", "section", "main", "article"]):
        cls = " ".join(tag.get("class", []))
        if any(n in cls.lower() for n in noise_classes):
            tag.decompose()

    # 尝试按文章容器提取
    for selector in ["article", '[role="main"]', "main", ".content", ".post",
                      ".article", "#content", "#main", ".documentation"]:
        container = soup.select_one(selector)
        if container:
            text = container.get_text(separator="\n", strip=True)
            if len(text) > 200:
                return text[:max_chars]

    # 回退：从 body 提取
    body = soup.find("body")
    if body:
        text = body.get_text(separator="\n", strip=True)
        return text[:max_chars]

    return soup.get_text(separator="\n", strip=True)[:max_chars]


def _simple_extract(raw: str, max_chars: int) -> str:
    """无 BeautifulSoup 时的简单文本提取。"""
    # 移除 HTML 标签
    text = re.sub(r'<[^>]+>', ' ', raw)
    # 合并空白
    text = re.sub(r'\s+', ' ', text)
    # 移除空行
    lines = [l.strip() for l in text.split('\n') if l.strip()]
    return '\n'.join(lines)[:max_chars]
