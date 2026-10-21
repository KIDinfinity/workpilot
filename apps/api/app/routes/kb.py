"""KB API：检索 / 带引用回答 / 流式 / 文档列表（Day17）。

安全边界：`workspace` 不允许从请求覆盖，`filters` 只允许白名单 key，为 W19 多空间隔离预留。
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.errors import AppError
from app.llm.gateway import LLMGateway
from app.rag.answer import REFUSAL, KBAnswer, ask, extract_citations, messages_for
from app.rag.retrieve import search
from app.rag.store import store
from app.routes.chat import sse

router = APIRouter(prefix="/v1/kb", tags=["kb"])
log = logging.getLogger(__name__)

FILTER_KEYS = {"source", "doc_id", "title", "section"}  # workspace 不可从请求覆盖


def get_gateway(request: Request) -> LLMGateway:
    return request.app.state.gateway


def _validate_filters(filters: dict[str, str] | None) -> dict[str, str]:
    if not filters:
        return {}
    bad = set(filters) - FILTER_KEYS
    if bad:
        raise AppError("invalid_filter", f"不允许的过滤字段: {sorted(bad)}", 422)
    return filters


class SearchReq(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    top_k: int | None = Field(default=None, ge=1, le=50)
    filters: dict[str, str] | None = None


class AskReq(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    top_k: int | None = Field(default=None, ge=1, le=20)
    filters: dict[str, str] | None = None


@router.post("/search")
async def kb_search(req: SearchReq) -> list[dict]:
    hits = await search(req.query, top_k=req.top_k, filters=_validate_filters(req.filters))
    return [h.model_dump() for h in hits]


@router.post("/ask", response_model=KBAnswer)
async def kb_ask(
    req: AskReq, gw: Annotated[LLMGateway, Depends(get_gateway)]
) -> KBAnswer:
    return await ask(req.question, gw, top_k=req.top_k, filters=_validate_filters(req.filters))


@router.post("/ask/stream")
async def kb_ask_stream(req: AskReq, gw: Annotated[LLMGateway, Depends(get_gateway)]):
    async def gen():
        try:
            filters = _validate_filters(req.filters)
            hits = await search(req.question, top_k=req.top_k, filters=filters)
            hits_data = [
                h.model_dump(exclude={"text"}) | {"snippet": h.text[:160]} for h in hits
            ]
            yield sse("retrieved", {"hits": hits_data})
            if not hits:
                yield sse("token", {"text": f"{REFUSAL}与该问题相关的内容。"})
                yield sse("done", {"refused": True, "citations": []})
                return
            msgs, ref = messages_for(req.question, hits)
            async for ev in gw.stream(msgs, temperature=0.1):
                if ev["type"] == "token":
                    yield sse("token", {"text": ev["text"]})
                else:
                    r = ev["result"]
                    yield sse(
                        "done",
                        {
                            "refused": r.content.strip().startswith(REFUSAL),
                            "prompt": ref,
                            "citations": [
                                c.model_dump() for c in extract_citations(r.content, hits)
                            ],
                            "usage": r.usage.model_dump(),
                            "cost": r.cost,
                            "latency_ms": r.latency_ms,
                            "ttft_ms": r.ttft_ms,
                        },
                    )
        except Exception:
            log.exception("kb ask stream failed")
            yield sse("error", {"message": "LLM 调用失败，请稍后重试"})

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/docs")
async def kb_docs() -> list[dict]:
    name = f"kb_{settings.workspace}"
    agg: dict[str, dict] = {}
    offset = None
    while True:
        points, offset = await store.client.scroll(
            name,
            limit=256,
            offset=offset,
            with_payload=["doc_id", "title", "source"],
            with_vectors=False,
        )
        for p in points:
            pl = p.payload or {}
            doc_id = str(pl.get("doc_id", ""))
            d = agg.setdefault(
                doc_id,
                {
                    "doc_id": doc_id,
                    "title": str(pl.get("title", "")),
                    "source": str(pl.get("source", "")),
                    "chunks": 0,
                },
            )
            d["chunks"] += 1
        if offset is None:
            break
    return list(agg.values())
