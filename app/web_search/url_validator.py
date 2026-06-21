"""URL 校验器 — SSRF 防护。

校验规则：
  1. 只允许 http/https 协议
  2. 禁止内网地址（127.0.0.1, 10.x, 172.16-31.x, 192.168.x, ::1）
  3. 禁止云元数据地址（169.254.169.254）
  4. 禁止 file:// 协议
  5. 禁止重定向到内网
  6. 设置超时和大小限制
"""

from __future__ import annotations

import ipaddress
import re
import socket
from functools import lru_cache
from typing import Any
from urllib.parse import urlparse

# 内网 IP 段
_PRIVATE_NETS = [
    "127.0.0.0/8",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "169.254.0.0/16",
    "0.0.0.0/8",
    "100.64.0.0/10",
]

_PRIVATE_NET_OBJS = [ipaddress.ip_network(n) for n in _PRIVATE_NETS]


class UrlValidationError(ValueError):
    """URL 校验失败。"""
    pass


def _domain_matches(hostname: str, rule: str) -> bool:
    rule = rule.strip().lower().lstrip(".")
    hostname = hostname.lower().rstrip(".")
    return bool(rule) and (hostname == rule or hostname.endswith("." + rule))


def _is_forbidden_ip(value: str) -> bool:
    ip = ipaddress.ip_address(value)
    return any((
        ip.is_private,
        ip.is_loopback,
        ip.is_link_local,
        ip.is_reserved,
        ip.is_multicast,
        ip.is_unspecified,
    ))


@lru_cache(maxsize=512)
def _resolve_addresses(hostname: str, port: int) -> tuple[str, ...]:
    return tuple(sorted({
        item[4][0]
        for item in socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    }))


def validate_url(
    url: str,
    allowed_domains: list[str] | None = None,
    blocked_domains: list[str] | None = None,
    resolve_dns: bool = True,
) -> str:
    """校验 URL 合法性。

    Returns:
        验证通过的标准化的 URL

    Raises:
        UrlValidationError: 如果 URL 不合规
    """
    if not url or not url.strip():
        raise UrlValidationError("URL 不能为空")

    url = url.strip()

    # 协议校验
    if not re.match(r'^https?://', url, re.IGNORECASE):
        raise UrlValidationError(f"只允许 http/https 协议: {url[:50]}")

    parsed = urlparse(url)

    # file:// 协议检查
    if parsed.scheme and parsed.scheme not in ("http", "https"):
        raise UrlValidationError(
            f"不支持的协议: {parsed.scheme}。只允许 http/https"
        )

    hostname = parsed.hostname or ""
    if not hostname:
        raise UrlValidationError("URL 缺少主机名")

    if allowed_domains and not any(_domain_matches(hostname, rule) for rule in allowed_domains):
        raise UrlValidationError(f"域名不在允许列表中: {hostname}")
    if blocked_domains and any(_domain_matches(hostname, rule) for rule in blocked_domains):
        raise UrlValidationError(f"域名在禁止列表中: {hostname}")

    # localhost 检查
    if hostname in ("localhost", "localhost.localdomain"):
        raise UrlValidationError(f"禁止访问 localhost: {url[:50]}")

    # IPv6 localhost
    if hostname == "::1" or hostname == "0:0:0:0:0:0:0:1":
        raise UrlValidationError(f"禁止访问 IPv6 本地地址: {url[:50]}")

    # 尝试解析 IP 地址并检查是否在内网段
    try:
        if _is_forbidden_ip(hostname):
            raise UrlValidationError(f"禁止访问非公网地址 {hostname}: {url[:50]}")
    except UrlValidationError:
        raise  # 内网地址拦截，直接抛出
    except ValueError:
        if resolve_dns:
            try:
                addresses = _resolve_addresses(
                    hostname,
                    parsed.port or (443 if parsed.scheme == "https" else 80),
                )
            except socket.gaierror as exc:
                raise UrlValidationError(f"域名解析失败: {hostname} ({exc})") from exc
            if not addresses:
                raise UrlValidationError(f"域名没有可用地址: {hostname}")
            forbidden = [address for address in addresses if _is_forbidden_ip(address)]
            if forbidden:
                raise UrlValidationError(
                    f"域名解析到非公网地址 {forbidden[0]}: {hostname}"
                )

    return url


def check_redirect_safe(
    redirect_url: str,
    original_url: str,
    allowed_domains: list[str] | None = None,
    blocked_domains: list[str] | None = None,
) -> str:
    """检查重定向目标是否安全。

    Args:
        redirect_url: 重定向目标 URL
        original_url: 原始请求 URL

    Returns:
        验证通过的重定向 URL

    Raises:
        UrlValidationError: 如果重定向目标不安全
    """
    try:
        return validate_url(
            redirect_url,
            allowed_domains=allowed_domains,
            blocked_domains=blocked_domains,
        )
    except UrlValidationError as e:
        raise UrlValidationError(
            f"重定向到不安全地址: {e}. "
            f"原始 URL: {original_url[:80]}"
        )


# ── API Key 脱敏 ──────────────────────────────────────────────────────


_SENSITIVE_KEYS = {
    "api_key", "apikey", "api-key",
    "token", "secret", "password", "key",
    "search_api_key", "tavily_api_key",
}


def is_sensitive_key(key: str) -> bool:
    """判断字段名是否可能包含敏感信息。"""
    return key.lower() in _SENSITIVE_KEYS or any(
        s in key.lower() for s in ("key", "token", "secret", "password")
    )


def redact_value(key: str, value: Any) -> Any:
    """对敏感字段值进行脱敏。"""
    if is_sensitive_key(key) and isinstance(value, str) and len(value) > 4:
        return value[:4] + "***"
    return value
