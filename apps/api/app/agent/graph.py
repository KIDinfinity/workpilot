"""LangGraph 状态图组装（W11 Day40）。

plan → act → tools → decide → synthesize，3 条条件边（continue→act / replan→plan /
finish→synthesize），synthesize → END。`checkpointer` 与 `interrupt_before` 为 Day41
（checkpoint / 人工审批）预留。
"""

from langgraph.graph import END, START, StateGraph

from app.agent import nodes
from app.agent.state import ResearchState


def route_after_decide(st: ResearchState) -> str:
    return st["decision"]["action"]  # "continue" | "replan" | "finish"


def build_graph(checkpointer=None, interrupt_before: list[str] | None = None):
    g = StateGraph(ResearchState)
    g.add_node("plan", nodes.plan_node)
    g.add_node("act", nodes.act_node)
    g.add_node("tools", nodes.tools_node)
    g.add_node("decide", nodes.decide_node)
    g.add_node("synthesize", nodes.synthesize_node)
    g.add_edge(START, "plan")
    g.add_edge("plan", "act")
    g.add_edge("act", "tools")
    g.add_edge("tools", "decide")
    g.add_conditional_edges(
        "decide", route_after_decide, {"continue": "act", "replan": "plan", "finish": "synthesize"}
    )
    g.add_edge("synthesize", END)
    return g.compile(checkpointer=checkpointer, interrupt_before=interrupt_before)
