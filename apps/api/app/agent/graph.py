"""LangGraph 状态图组装（W11 Day40 / Day41 韧性加固 / Day43 会话记忆 / Day44 长期记忆）。

summarize → recall → plan → act → tools → decide → synthesize → remember，3 条条件边
（continue→act / replan→plan / finish→synthesize）。Day41：plan/act/decide/synthesize 加
节点级 RetryPolicy（工具不重试，错误已在 execute() 转 ok=False），checkpointer 用于断点
续跑。Day43：START 先过 summarize 节点，历史过长时滚动压缩，再进入 plan。Day44：
plan 前加 recall（检索长期记忆注入提示词），synthesize 后加 remember（从用户消息抽取
记忆写入 Qdrant，失败不影响主流程）。Day45：act 后加 approve 节点（写工具人工审批），
act →（write）approve →（批准）tools /（拒绝）decide。
"""

from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy

from app.agent import context, hitl, nodes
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
    g.add_node("summarize", context.summarize_node, retry_policy=LLM_RETRY)
    g.add_node("recall", nodes.recall_node)
    g.add_node("plan", nodes.plan_node, retry_policy=LLM_RETRY)
    g.add_node("act", nodes.act_node, retry_policy=LLM_RETRY)
    g.add_node("approve", hitl.approve_node)  # 写工具的人工审批闸（interrupt）
    g.add_node("tools", nodes.tools_node)  # 工具不重试：错误已在 execute() 中转为 ok=False
    g.add_node("decide", nodes.decide_node, retry_policy=LLM_RETRY)
    g.add_node("synthesize", nodes.synthesize_node, retry_policy=LLM_RETRY)
    g.add_node("remember", nodes.remember_node, retry_policy=LLM_RETRY)
    g.add_edge(START, "summarize")
    g.add_edge("summarize", "recall")
    g.add_edge("recall", "plan")
    g.add_edge("plan", "act")
    g.add_conditional_edges(
        "act", hitl.route_after_act, {"approve": "approve", "tools": "tools"}
    )
    g.add_conditional_edges(
        "approve", hitl.route_after_approve, {"tools": "tools", "decide": "decide"}
    )
    g.add_edge("tools", "decide")
    g.add_conditional_edges(
        "decide", route_after_decide, {"continue": "act", "replan": "plan", "finish": "synthesize"}
    )
    g.add_edge("synthesize", "remember")
    g.add_edge("remember", END)
    return g.compile(checkpointer=checkpointer, interrupt_before=interrupt_before)
