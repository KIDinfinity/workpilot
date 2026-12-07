"""LangGraph 状态图组装（W11 Day40 / Day41 韧性加固）。

plan → act → tools → decide → synthesize，3 条条件边（continue→act / replan→plan /
finish→synthesize），synthesize → END。Day41：plan/act/decide/synthesize 加节点级
RetryPolicy（工具不重试，错误已在 execute() 转 ok=False），checkpointer 用于断点续跑。
"""

from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy

from app.agent import nodes
from app.agent.state import ResearchState
from app.llm.gateway import LLMUnavailable


def is_transient(exc: Exception) -> bool:
    if isinstance(exc, LLMUnavailable):
        return False  # Gateway 已穷尽所有 provider，再重试只会拖长失败
    return isinstance(exc, (ValueError, TimeoutError, ConnectionError))  # 含结构化输出校验失败


# 节点级重试：只重试瞬时错误；max_attempts=2 = 首次 + 1 次重试
LLM_RETRY = RetryPolicy(max_attempts=2, initial_interval=0.5, backoff_factor=2.0, retry_on=is_transient)


def route_after_decide(st: ResearchState) -> str:
    return st["decision"]["action"]  # "continue" | "replan" | "finish"


def build_graph(checkpointer=None, interrupt_before: list[str] | None = None):
    g = StateGraph(ResearchState)
    g.add_node("plan", nodes.plan_node, retry_policy=LLM_RETRY)
    g.add_node("act", nodes.act_node, retry_policy=LLM_RETRY)
    g.add_node("tools", nodes.tools_node)  # 工具不重试：错误已在 execute() 中转为 ok=False
    g.add_node("decide", nodes.decide_node, retry_policy=LLM_RETRY)
    g.add_node("synthesize", nodes.synthesize_node, retry_policy=LLM_RETRY)
    g.add_edge(START, "plan")
    g.add_edge("plan", "act")
    g.add_edge("act", "tools")
    g.add_edge("tools", "decide")
    g.add_conditional_edges(
        "decide", route_after_decide, {"continue": "act", "replan": "plan", "finish": "synthesize"}
    )
    g.add_edge("synthesize", END)
    return g.compile(checkpointer=checkpointer, interrupt_before=interrupt_before)
