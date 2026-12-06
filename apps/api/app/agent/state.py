"""LangGraph 状态定义（W11 Day40）。

把 W10 的 `AgentState`（局部可变对象）转成显式的 `ResearchState(TypedDict)`，
供 StateGraph 各节点读写。state 里存 dict 而非 Pydantic 对象：Day41 的 checkpointer
要序列化整个 state，dict 最稳。

`observations` / `errors` 用 `Annotated[list, operator.add]` 声明 reducer，多个步骤的
增量观察会自动累加；其余字段默认覆盖。
"""

import operator
from typing import Annotated, Any, TypedDict

from app.agent.schemas import AgentState, Observation, Plan


class ResearchState(TypedDict, total=False):
    task: str
    plan: dict | None  # Plan.model_dump()；存 dict 便于 checkpoint 序列化
    current_step: int
    pending_call: dict | None  # act → tools 传递：{step_id, goal, tool, args_json, thought}
    observations: Annotated[list[dict], operator.add]
    decision: dict | None
    report: dict | None  # {"report": {...}, "markdown": "..."}
    step_count: int
    replans: int
    seen_calls: dict[str, int]
    tokens_used: int
    cost_cny: float
    last_usage: dict | None  # 供事件适配器读取本节点的 usage
    stop_reason: str | None
    errors: Annotated[list[str], operator.add]


def initial_state(task: str) -> ResearchState:
    return ResearchState(
        task=task,
        plan=None,
        current_step=0,
        step_count=0,
        replans=0,
        seen_calls={},
        tokens_used=0,
        cost_cny=0.0,
        observations=[],
        errors=[],
    )


def to_agent_state(st: ResearchState) -> AgentState:
    """把图状态转成 W10 的 AgentState，让 steps.* 无需修改即可复用。"""
    return AgentState(
        task=st["task"],
        plan=Plan(**st["plan"]) if st.get("plan") else None,
        current=st.get("current_step", 0),
        observations=[Observation(**o) for o in st.get("observations", [])],
        step_count=st.get("step_count", 0),
        replans=st.get("replans", 0),
        tokens_used=st.get("tokens_used", 0),
        cost_cny=st.get("cost_cny", 0.0),
        seen_calls=st.get("seen_calls", {}),
    )


def add_usage(st: ResearchState, u: dict | None) -> dict[str, Any]:
    if not u:
        return {"last_usage": None}
    return {
        "tokens_used": st.get("tokens_used", 0) + int(u["tokens"]),
        "cost_cny": st.get("cost_cny", 0.0) + u["cost_cny"],
        "last_usage": u,
    }
