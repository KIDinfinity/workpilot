"""W12 Day44 Step4：长期记忆测试（Qdrant :memory: + 假 embedding + 假 extractor）。

覆盖：写入去重（同义改写 → updated 而非新增）、偏好常驻兜底（相似检索召回不到）、
写入前脱敏、删除、低重要度候选不写入。
"""

import pytest
from qdrant_client import AsyncQdrantClient

from app.agent import memory, nodes
from app.agent.memory import MemoryCandidate, MemoryExtraction, MemoryStore


async def fake_embed(t: str) -> list[float]:
    if "结论" in t:
        return [1.0, 0.0, 0.0, 0.0]
    if "Qdrant" in t:
        return [0.0, 1.0, 0.0, 0.0]
    return [0.0, 0.0, 1.0, 0.0]


@pytest.fixture
async def store():
    s = MemoryStore(AsyncQdrantClient(location=":memory:"), fake_embed, dim=4)
    await s.ensure()
    return s


async def test_dedupe_updates(store):
    _, a1 = await store.upsert(
        MemoryCandidate(text="报告用中文且先给结论", type="preference", importance=0.9), "r1"
    )
    _, a2 = await store.upsert(
        MemoryCandidate(text="以后报告先给结论", type="preference", importance=1.0), "r2"
    )
    assert (a1, a2) == ("created", "updated")
    assert len(await store.list_all()) == 1


async def test_preference_injected_even_if_unrelated(store):
    await store.upsert(MemoryCandidate(text="报告先给结论", type="preference", importance=0.9), "r1")
    assert await store.search("调研 Qdrant payload 过滤") == []  # 相似检索召回不到
    assert (await store.preferences())[0]["text"] == "报告先给结论"  # 常驻偏好兜底


async def test_secret_redacted(store):
    await store.upsert(MemoryCandidate(text="我的 token=abc123 别忘了", type="fact", importance=0.9), "r1")
    assert "abc123" not in (await store.list_all())[0]["text"]


async def test_delete(store):
    pid, _ = await store.upsert(MemoryCandidate(text="记住我用中文", type="preference", importance=0.9), "r1")
    assert len(await store.list_all()) == 1
    await store.delete(pid)
    assert await store.list_all() == []


async def test_remember_low_importance_not_written(store, monkeypatch):
    monkeypatch.setattr(memory, "_store", store)

    async def fake_extract(model_cls, messages, gw=None, **kw):
        return MemoryExtraction(
            memories=[MemoryCandidate(text="一次性任务内容", type="fact", importance=0.3)]
        ), {"tokens": 0, "cost_cny": 0.0}

    monkeypatch.setattr(nodes, "generate_structured_with_usage", fake_extract)
    out = await nodes.remember_node({"task": "调研 FastAPI lifespan 的用法"}, {"configurable": {"run_id": "r1"}})
    assert out == {"memory_writes": []}
    assert await store.list_all() == []
