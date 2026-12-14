"""LangGraph 状态定义（W11 Day40 / W12 Day43）。

把 W10 的 `AgentState`（局部可变对象）转成显式的 `ResearchState(TypedDict)`，
供 StateGraph 各节点读写。state 里存 dict 而非 Pydantic 对象：Day41 的 checkpointer
要序列化整个 state，dict 最稳。

Day43：`messages` / `summary` 承载会话记忆（thread_id 绑定 conversation），
`add_messages` 按 id 追加 / 替换 / 删除；`observations` / `errors` 换成「None 即清空」
的 `resettable_add`，让每一轮运行能显式重置单次运行字段。
"""

from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage, HumanMessage
from langgraph.graph.message import add_messages

from app.agent.context import history_for_prompt
from app.agent.schemas import AgentState, Observation, Plan


def resettable_add(left: list | None, right: list | None) -> list:
    """收到 None 清空，否则追加。用于每轮需要重置的累积字段。"""
    if right is None:
        return []
    return (left or []) + right


class ResearchState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]  # 会话：用户任务 + 最终报告
    summary: str  # 更早对话的滚动摘要
    task: str
    plan: dict | None  # Plan.model_dump()；存 dict 便于 checkpoint 序列化
    current_step: int
    pending_call: dict | None  # act → tools 传递：{step_id, goal, tool, args_json, thought}
    observations: Annotated[list[dict], resettable_add]
    decision: dict | None
    report: dict | None  # {"report": {...}, "markdown": "..."}
    step_count: int
    replans: int
    seen_calls: dict[str, int]
    tokens_used: int
    cost_cny: float
    last_usage: dict | None  # 供事件适配器读取本节点的 usage
    stop_reason: str | None
    errors: Annotated[list[str], resettable_add]
    memories: list[str]  # W12 Day44：recall 检索到的长期记忆（注入 plan / synthesize）
    memory_writes: list[dict]  # W12 Day44：remember 写入结果 [{"id", "action"}]


def new_turn_input(task: str) -> dict:
    """每一轮运行的输入：追加用户消息，并重置所有单次运行字段（messages / summary 不重置）。"""
    return {
        "task": task,
        "messages": [HumanMessage(content=task)],
        "plan": None,
        "current_step": 0,
        "pending_call": None,
        "observations": None,
        "errors": None,
        "decision": None,
        "report": None,
        "step_count": 0,
        "replans": 0,
        "seen_calls": {},
        "tokens_used": 0,
        "cost_cny": 0.0,
        "last_usage": None,
        "stop_reason": None,
        "memories": [],
        "memory_writes": [],
    }


def initial_state(task: str) -> ResearchState:
    return ResearchState(**new_turn_input(task))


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
        history=history_for_prompt(st),
        memories=st.get("memories", []),
    )


def add_usage(st: ResearchState, u: dict | None) -> dict[str, Any]:
    if not u:
        return {"last_usage": None}
    return {
        "tokens_used": st.get("tokens_used", 0) + int(u["tokens"]),
        "cost_cny": st.get("cost_cny", 0.0) + u["cost_cny"],
        "last_usage": u,
    }
