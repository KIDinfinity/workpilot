"""web_search：搜索公开互联网（最新版本 / 发布说明 / 第三方库文档）。

优先级：Tavily（有 key）→ ddgs 兜底（无 key / 被限流）。
不要用于团队内部规范或本项目代码问题（那些走 kb_search / gitea）。
"""

import asyncio

from pydantic import BaseModel, Field
from tavily import AsyncTavilyClient

from app.core.config import settings
from app.tools.common import clip, wrap_untrusted
from app.tools.registry import SourceRef, ToolOutput, register


class WebSearchArgs(BaseModel):
    query: str = Field(..., min_length=2, max_length=300)
    max_results: int = Field(5, ge=1, le=8)


async def _search(q: str, n: int) -> list[dict]:
    if settings.tavily_api_key:
        res = await AsyncTavilyClient(
            api_key=settings.tavily_api_key.get_secret_value()
        ).search(q, max_results=n)
        return [
            {"title": r["title"], "url": r["url"], "snippet": r["content"]}
            for r in res.get("results", [])
        ]
    from ddgs import DDGS  # 备选：无 key 时

    rows = await asyncio.to_thread(lambda: DDGS().text(q, max_results=n))
    return [{"title": r["title"], "url": r["href"], "snippet": r["body"]} for r in rows]


@register(
    name="web_search",
    args_model=WebSearchArgs,
    timeout_s=20,
    description="搜索公开互联网，用于最新版本、发布说明、第三方库文档等知识库里没有的公开信息。"
    "不要用于团队内部规范或本项目代码问题。",
)
async def web_search(args: WebSearchArgs) -> ToolOutput:
    items = await _search(args.query, args.max_results)
    body = "\n".join(f"- {i['title']}\n  url: {i['url']}\n  {i['snippet'][:400]}" for i in items)
    return ToolOutput(
        text=wrap_untrusted("web", clip(body or "（无结果）")),
        sources=[SourceRef(kind="web", ref=i["url"], title=i["title"]) for i in items],
    )
