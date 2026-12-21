"""HTTP 模式正向验证（Day47）：带 token 连上 streamable-http，打印工具名。

用法：
    MCP_HTTP_TOKEN=<token> uv run python scripts/check_http.py
预期输出：
    ['kb_search', 'kb_ask', 'gitea_repo_read']
"""
import asyncio
import os

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    token = os.getenv("MCP_HTTP_TOKEN", "")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with streamablehttp_client("http://127.0.0.1:8100/mcp", headers=headers) as (r, w, _):
        async with ClientSession(r, w) as session:
            await session.initialize()
            tools = await session.list_tools()
            print([t.name for t in tools.tools])


if __name__ == "__main__":
    asyncio.run(main())
