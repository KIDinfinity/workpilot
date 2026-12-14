"""SP-B 迷你流程（W12 Day45）：需求 → 任务拆解 → 批量审批 → 自动创建 Issue。

节点：
- breakdown：`structured_with_usage(TaskBreakdown)` 把需求拆成任务，并把每个任务渲染成
  一条 Issue 草稿（title + Markdown body，body 由任务描述 + 类型 + 验收标准渲染）。
- review：`interrupt({"kind": "issue_batch_approval", "drafts": [...]})` 暂停，把草稿交给
  人审批；resume 支持 approve / reject / edit（edited_drafts）。
- create：逐个 `execute("gitea_issue_create", ..., approved=True)` 建 Issue。

已知限制（W17–18 场景包 MVP 再解决）：create 中途失败恢复会整节点重跑，可能重复创建；
后续按「每个 Issue 一个审批 + 已创建列表写回 state」改造。
"""

import json
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.core.config import settings
from app.llm.gateway import LLMGateway
from app.llm.schemas import TaskBreakdown
from app.llm.structured import generate_structured_with_usage
from app.tools.registry import execute


class SPBState(TypedDict, total=False):
    requirement: str  # 需求原文
    breakdown: dict  # TaskBreakdown.model_dump()
    drafts: list[dict]  # 每条任务一份 Issue 草稿 {title, type, estimate_hours, body}
    decision: dict  # review 的 resume 值
    created: list[dict]  # 创建结果 {title, ok, text, error}


def _render_body(task: dict) -> str:
    return (
        f"**任务**：{task['title']}\n\n"
        f"**类型**：{task['type']}（预估 {task['estimate_hours']}h）\n\n"
        f"**验收标准**：{task['acceptance']}"
    )


def build_spb_graph(checkpointer=None, gw: LLMGateway | None = None):
    gw = gw or LLMGateway(settings)

    async def breakdown_node(st: SPBState) -> dict:
        obj, _usage = await generate_structured_with_usage(
            TaskBreakdown,
            [{"role": "user", "content": st["requirement"]}],
            gw=gw,
        )
        breakdown = obj.model_dump()
        drafts = [
            {
                "title": t["title"],
                "type": t["type"],
                "estimate_hours": t["estimate_hours"],
                "body": _render_body(t),
            }
            for t in breakdown["tasks"]
        ]
        return {"breakdown": breakdown, "drafts": drafts}

    async def review_node(st: SPBState) -> dict:
        # interrupt 之前不做任何副作用：恢复时本节点从头重跑，interrupt() 直接返回 resume 值
        resp = interrupt({"kind": "issue_batch_approval", "drafts": st["drafts"]})
        decision = (resp or {}).get("decision")
        if decision == "approve":
            return {"decision": {"approved": True}}
        if decision == "edit":
            edited = (resp or {}).get("edited_drafts") or st["drafts"]
            return {"decision": {"approved": True}, "drafts": edited}
        # reject / 未知值：fail-safe，一律不创建
        return {"decision": {"approved": False}}

    async def create_node(st: SPBState) -> dict:
        created = []
        for d in st["drafts"]:
            r = await execute(
                "gitea_issue_create",
                json.dumps({"title": d["title"], "body": d["body"]}, ensure_ascii=False),
                approved=True,
            )
            created.append(
                {"title": d["title"], "ok": r.ok, "text": r.content, "error": r.error}
            )
        return {"created": created}

    def route_after_review(st: SPBState) -> str:
        return "create" if st.get("decision", {}).get("approved") else END

    g = StateGraph(SPBState)
    g.add_node("breakdown", breakdown_node)
    g.add_node("review", review_node)
    g.add_node("create", create_node)
    g.add_edge(START, "breakdown")
    g.add_edge("breakdown", "review")
    g.add_conditional_edges("review", route_after_review, {"create": "create", END: END})
    g.add_edge("create", END)
    return g.compile(checkpointer=checkpointer)
