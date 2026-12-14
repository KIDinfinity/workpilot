"""跨会话长期记忆（W12 Day44 · M7.3 Memory）。

记忆 ≠ 知识库：知识库存文档原文（M2），记忆存「关于用户 / 项目」的少量稳定事实与偏好，
条数少、需要可查可删。写入侧用「结构化抽取 + 重要度阈值 + 相似度去重」，读取侧用
「相似召回（事实）+ 常驻偏好（按重要度取 top）」，写入前统一正则脱敏。

collection 按 workspace 划分（`memories_{workspace}`），本周固定 `default`；W19 加登录后
从用户身份获取，不从请求参数直接拼 collection 名。
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import Awaitable, Callable, Literal

from pydantic import BaseModel, Field
from qdrant_client import AsyncQdrantClient, models

from app.security.redact import redact

log = logging.getLogger("workpilot.memory")

MemoryType = Literal["preference", "fact", "project_context"]
DUP_THRESHOLD, WRITE_THRESHOLD = 0.9, 0.6


class MemoryCandidate(BaseModel):
    text: str = Field(..., max_length=300)
    type: MemoryType
    importance: float = Field(..., ge=0, le=1)


class MemoryExtraction(BaseModel):
    memories: list[MemoryCandidate] = Field(default_factory=list, max_length=5)


class MemoryStore:
    def __init__(
        self,
        client: AsyncQdrantClient,
        embed: Callable[[str], Awaitable[list[float]]],
        workspace: str = "default",
        dim: int = 1024,
    ):
        self.c, self.embed, self.dim = client, embed, dim
        self.col = f"memories_{workspace}"

    async def ensure(self) -> None:
        if not await self.c.collection_exists(self.col):
            await self.c.create_collection(
                self.col, vectors_config=models.VectorParams(
                    size=self.dim, distance=models.Distance.COSINE
                )
            )

    async def upsert(self, cand: MemoryCandidate, run_id: str) -> tuple[str, str]:
        text = redact(cand.text)
        vec = await self.embed(text)
        hits = (await self.c.query_points(self.col, query=vec, limit=1, with_payload=True)).points
        if hits and hits[0].score > DUP_THRESHOLD:
            pid, action = str(hits[0].id), "updated"
        else:
            pid, action = str(uuid.uuid4()), "created"
        payload = {
            "text": text,
            "type": cand.type,
            "importance": cand.importance,
            "source_run": run_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        await self.c.upsert(self.col, points=[models.PointStruct(id=pid, vector=vec, payload=payload)])
        return pid, action

    async def search(self, query: str, k: int = 3, min_score: float = 0.35) -> list[dict]:
        res = await self.c.query_points(
            self.col, query=await self.embed(query), limit=k, with_payload=True
        )
        return [{"id": str(p.id), **p.payload} for p in res.points if p.score >= min_score]

    async def preferences(self, k: int = 2) -> list[dict]:
        flt = models.Filter(must=[models.FieldCondition(key="type", match=models.MatchValue(value="preference"))])
        points, _ = await self.c.scroll(self.col, scroll_filter=flt, limit=50, with_payload=True)
        return sorted(({"id": str(p.id), **p.payload} for p in points), key=lambda m: -m["importance"])[:k]

    async def list_all(self, limit: int = 100) -> list[dict]:
        points, _ = await self.c.scroll(self.col, limit=limit, with_payload=True)
        return [{"id": str(p.id), **p.payload} for p in points]

    async def delete(self, pid: str) -> None:
        await self.c.delete(self.col, points_selector=models.PointIdsList(points=[pid]), wait=True)


# 进程级单例：lifespan 里 set_store() 挂到 app.state；测试中替换 _store 以隔离。
_store: MemoryStore | None = None


def set_store(store: MemoryStore) -> None:
    global _store
    _store = store


def get_store() -> MemoryStore:
    if _store is None:
        raise RuntimeError("memory store not initialized")
    return _store
