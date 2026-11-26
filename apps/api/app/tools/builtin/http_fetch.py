"""http_fetch：抓取单个公开 http/https URL 的正文（P2，带 SSRF 防护）。

安全要点：
- 仅 http/https、仅公网 IP：DNS 解析后逐条检查 IP，而非检查域名字符串（域名可解析到内网）。
- 手动跟随重定向（follow_redirects=False），每次跳转前重新校验目标，最多 3 次。
- 只读响应前 200KB，去 HTML 标签后 clip + wrap_untrusted。

DNS rebinding 的残余风险（解析结果在请求时被切换）记到 W15 Backlog。
"""

import asyncio
import html
import ipaddress
import re
import socket
from urllib.parse import urljoin, urlparse

import httpx
from pydantic import BaseModel, Field

from app.tools.common import clip, wrap_untrusted
from app.tools.registry import SourceRef, ToolOutput, register

MAX_BYTES = 200 * 1024
MAX_REDIRECTS = 3


async def assert_public_url(url: str) -> None:
    """校验 URL 只指向公网地址；内网/回环/链路本地等一律拒绝。"""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("only http/https URLs allowed")
    port = u.port or (443 if u.scheme == "https" else 80)
    infos = await asyncio.to_thread(socket.getaddrinfo, u.hostname, port)
    for *_, sockaddr in infos:
        ip = ipaddress.ip_address(sockaddr[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            raise PermissionError(f"blocked address: {ip}")


def _strip_html(text: str) -> str:
    """去掉脚本/样式/标签，折叠空白后返回纯文本。"""
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    return html.unescape(re.sub(r"\s+", " ", text)).strip()


class FetchArgs(BaseModel):
    url: str = Field(..., min_length=8, max_length=2000, description="要抓取的 http/https URL")


@register(
    name="http_fetch",
    args_model=FetchArgs,
    timeout_s=15,
    description="抓取单个公开 http/https 网页正文（仅公网地址，防 SSRF；自动跟随最多 3 次重定向）。",
)
async def http_fetch(args: FetchArgs) -> ToolOutput:
    url = args.url
    seen: set[str] = set()
    async with httpx.AsyncClient(follow_redirects=False, timeout=15) as c:
        for _ in range(MAX_REDIRECTS + 1):
            await assert_public_url(url)
            if url in seen:
                raise ValueError("redirect loop")
            seen.add(url)
            r = await c.get(url)
            if r.status_code in (301, 302, 303, 307, 308):
                loc = r.headers.get("location")
                if not loc:
                    break
                url = urljoin(url, loc)
                continue
            r.raise_for_status()
            text = _strip_html(r.content[:MAX_BYTES].decode("utf-8", errors="replace"))
            return ToolOutput(
                text=wrap_untrusted(f"web:{url}", clip(text)),
                sources=[SourceRef(kind="web", ref=url, title=url)],
            )
    raise ValueError(f"too many redirects (>{MAX_REDIRECTS})")
