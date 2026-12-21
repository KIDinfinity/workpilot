"""WorkPilot MCP Server：薄适配层，只通过 HTTP 调 WorkPilot API，不 import 后端代码。

只读暴露三个工具 + 一个资源 + 一个 prompt：
- kb_search / kb_ask：知识库检索 / 带引用问答
- gitea_repo_read：读取 Gitea 仓库文件
- workpilot://docs/{doc_id}：按文档 id 取回所有 chunk 原文
- research_brief：研究简报 prompt 模板

安全边界：写工具一律不暴露；鉴权通过 WORKPILOT_API_TOKEN 透传（Day47 才会加 MCP 侧鉴权）。
"""
import argparse
import logging
import os
import sys

import httpx
from mcp.server.fastmcp import FastMCP

logging.basicConfig(stream=sys.stderr, level=logging.INFO)  # stdio 下绝不能写 stdout

API_URL = os.getenv("WORKPILOT_API_URL", "http://127.0.0.1:8000")
API_TOKEN = os.getenv("WORKPILOT_API_TOKEN", "")  # 本地 dev 可空
TIMEOUT = float(os.getenv("WORKPILOT_TIMEOUT", "60"))

mcp = FastMCP("workpilot")


async def _post(path: str, payload: dict) -> dict:
    headers = {"Authorization": f"Bearer {API_TOKEN}"} if API_TOKEN else {}
    async with httpx.AsyncClient(base_url=API_URL, timeout=TIMEOUT, headers=headers) as c:
        r = await c.post(path, json=payload)
        if r.status_code >= 400:
            raise RuntimeError(f"WorkPilot API {path} -> {r.status_code}: {r.text[:200]}")
        return r.json()


async def _get(path: str) -> dict:
    headers = {"Authorization": f"Bearer {API_TOKEN}"} if API_TOKEN else {}
    async with httpx.AsyncClient(base_url=API_URL, timeout=TIMEOUT, headers=headers) as c:
        r = await c.get(path)
        if r.status_code >= 400:
            raise RuntimeError(f"WorkPilot API {path} -> {r.status_code}: {r.text[:200]}")
        return r.json()


@mcp.tool()
async def kb_search(query: str, top_k: int = 5) -> str:
    """在 WorkPilot 团队知识库中检索原文片段（只读）。适合查规范、文档、历史决策的原文。"""
    data = await _post("/v1/kb/search", {"query": query, "top_k": max(1, min(top_k, 10))})
    # 实际接口返回裸 list[Hit]，而非 {"hits": [...]}
    hits = data if isinstance(data, list) else data.get("hits", [])
    if not hits:
        return "知识库中没有找到相关内容。"
    return "\n\n".join(
        f"[{i}] 《{h['title']}》{h['section']}（{h['source']}，score={h['score']:.2f}）\n{h['text'][:800]}"
        for i, h in enumerate(hits, 1)
    )


@mcp.tool()
async def kb_ask(question: str) -> str:
    """向 WorkPilot 知识库提问，返回带引用编号的答案；知识不足时会明确拒答。"""
    data = await _post("/v1/kb/ask", {"question": question})
    # Citation 用 n（不是 index）作为引用编号
    cites = "\n".join(
        f"[{c['n']}] {c['doc_title']}（{c['source']}）" for c in data.get("citations", [])
    )
    return f"{data['answer']}\n\n引用：\n{cites or '（无）'}"


@mcp.tool()
async def gitea_repo_read(repo: str, path: str = "README.md") -> str:
    """读取 Gitea 仓库中的单个文件内容（只读）。repo 形如 owner/repo，如 infinity/workpilot。"""
    data = await _post(
        "/v1/tools/invoke",
        {"name": "gitea_repo_read", "args": {"repo": repo, "path": path}},
    )
    if not data.get("ok"):
        raise RuntimeError(data.get("error") or "gitea_repo_read failed")
    return str(data["output"])


@mcp.resource("workpilot://docs/{doc_id}")
async def get_doc(doc_id: str) -> str:
    """按文档 id 取回该文档的全部 chunk 原文（按 chunk_index 排序）。"""
    chunks = await _get(f"/v1/kb/docs/{doc_id}/chunks")
    if not chunks:
        return f"文档 {doc_id} 没有内容。"
    return "\n\n".join(
        f"## {c.get('section') or f'片段 {c.get('chunk_index', i + 1)}'}\n{c['text']}"
        for i, c in enumerate(chunks)
    )


@mcp.prompt()
def research_brief(topic: str) -> str:
    """生成「研究简报」任务模板：检索 → 背景/现状/方案/建议，结论必须标注来源。"""
    return (
        f"请针对「{topic}」做一份研究简报，按以下步骤执行：\n"
        f"1. 先用 kb_search 检索 {topic}，收集知识库里的规范、文档、历史决策原文；\n"
        f"2. 归纳背景与现状；\n"
        f"3. 给出至少 3 个可选方案及各自取舍；\n"
        f"4. 给出最终建议；\n"
        f"5. 结论必须用 [n] 标注来源，来源不足时明确说明缺口。"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="WorkPilot MCP Server")
    parser.add_argument("--transport", choices=("stdio", "http"), default="stdio",
                        help="stdio（本地子进程）或 http（streamable-http，带 Bearer 鉴权）")
    args = parser.parse_args()

    if args.transport == "http":
        import uvicorn

        from auth import BearerAuthMiddleware

        app = BearerAuthMiddleware(mcp.streamable_http_app(), os.getenv("MCP_HTTP_TOKEN", ""))
        uvicorn.run(app, host=os.getenv("MCP_HTTP_HOST", "127.0.0.1"),  # 默认只监听本机
                    port=int(os.getenv("MCP_HTTP_PORT", "8100")))
    else:
        mcp.run()  # 默认 stdio

