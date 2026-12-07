"""v1 运行器（W11 Day40）。

用 `graph.astream(..., stream_mode="updates")` 驱动状态图，把每个节点的增量映射为
与 v0 同构的 `AgentEvent` 流。`recursion_limit` 显式调到 60（默认 25，8 步 × 3 节点
会超），业务层停止条件（max_steps / token_budget / repeated_calls）仍先触发。
"""

import itertools
from collections.abc import AsyncIterator

from app.agent.events import updates_to_events
from app.agent.graph import build_graph
from app.agent.schemas import AgentEvent
from app.agent.state import initial_state

_SENTINEL = object()


async def run_v1_events(
    task: str, *, run_id: str, graph=None, input_state: dict | None = _SENTINEL
) -> AsyncIterator[AgentEvent]:
    graph = graph or build_graph()
    seq = itertools.count(1)
    totals = {"step_count": 0, "tokens_used": 0, "cost_cny": 0.0, "stop_reason": None}
    config = {"recursion_limit": 60, "configurable": {"thread_id": run_id}}
    if input_state is _SENTINEL:
        input_state = initial_state(task)
    # input_state=None 表示「从 checkpoint 续跑」（resume）
    async for chunk in graph.astream(input_state, config, stream_mode="updates"):
        for node, upd in chunk.items():
            upd = upd or {}
            totals.update({k: upd[k] for k in totals if k in upd})
            for type_, data, usage in updates_to_events(node, upd):
                yield AgentEvent(
                    type=type_, run_id=run_id, seq=next(seq), data=data, usage=usage
                )
    yield AgentEvent(
        type="done",
        run_id=run_id,
        seq=next(seq),
        data={
            "stop_reason": totals["stop_reason"],
            "steps": totals["step_count"],
            "tokens": totals["tokens_used"],
            "cost_cny": round(totals["cost_cny"], 4),
        },
    )
