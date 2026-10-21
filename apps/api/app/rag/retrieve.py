"""检索：dense（bge-m3）+ metadata 过滤 + 可选分数阈值。

`query_points` 是 Qdrant 统一查询入口，W5 的 hybrid / rerank 也走这里。
`search()` 会在 W9 变成 `kb_search` 工具，供 Agent 调用。
"""

from pydantic import BaseModel
from qdrant_client import models

from app.core.config import settings
from app.rag.embedding import embedder
from app.rag.store import store


class Hit(BaseModel):
    chunk_id: str
    score: float
    doc_id: str
    title: str
    section: str
    source: str
    text: str


async def search(
    query: str,
    top_k: int | None = None,
    workspace: str | None = None,
    filters: dict[str, str] | None = None,
    score_threshold: float | None = None,
    collection: str | None = None,
) -> list[Hit]:
    ws = workspace or settings.workspace
    vec = (await embedder.embed([query]))[0]  # bge-m3 查询无需加指令前缀
    must = [
        models.FieldCondition(key=k, match=models.MatchValue(value=v))
        for k, v in (filters or {}).items()
    ]
    threshold = (
        score_threshold if score_threshold is not None else settings.score_threshold
    )
    res = await store.client.query_points(
        collection or f"kb_{ws}",
        query=vec,
        limit=top_k or settings.top_k,
        query_filter=models.Filter(must=must) if must else None,
        score_threshold=threshold,
        with_payload=True,
    )
    payload_keys = ("doc_id", "title", "section", "source", "text")
    return [
        Hit(
            chunk_id=str(p.id),
            score=p.score,
            **{k: str(p.payload.get(k, "")) for k in payload_keys},
        )
        for p in res.points
    ]
