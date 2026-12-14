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
from app.agent.state import new_turn_input

_SENTINEL = object()


async def run_v1_events(
    task: str,
    *,
    run_id: str,
    graph=None,
    thread_id: str | None = None,
    input_state: dict | None = _SENTINEL,
) -> AsyncIterator[AgentEvent]:
    graph = graph or build_graph()
    thread_id = thread_id or run_id  # W12 Day43：thread_id 绑定 conversation，同一会话共享 checkpoint
    seq = itertools.count(1)
    totals = {"step_count": 0, "tokens_used": 0, "cost_cny": 0.0, "stop_reason": None, "memory_writes": []}
    config = {"recursion_limit": 60, "configurable": {"thread_id": thread_id, "run_id": run_id}}
    if input_state is _SENTINEL:
        input_state = new_turn_input(task)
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
            "memory_writes": totals["memory_writes"],
        },
    )
