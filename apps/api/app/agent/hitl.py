"""Human-in-the-loop 审批（W12 Day45）。

写工具在执行前经 `interrupt()` 暂停整张图，把「工具名 + 可编辑参数」交给调用方；
`Command(resume={"decision": ...})` 续跑时本节点从开头重跑、`interrupt()` 直接返回
resume 值。决策只接受 approve / edit，未知值一律按拒绝处理（fail-safe）。

两道闸纵深防御：图结构（approve 节点）保证流程，`execute(approved=...)` 保证即使
图写错 / 新增调用路径 / MCP 暴露工具，执行层仍拦截未审批的写操作。
"""

import json

from langgraph.types import interrupt

from app.agent.schemas import Observation
from app.agent.state import ResearchState
from app.tools.registry import get_tool


def route_after_act(st: ResearchState) -> str:
    t = get_tool((st.get("pending_call") or {}).get("tool") or "")
    return "approve" if t and t.permission != "read" else "tools"


def route_after_approve(st: ResearchState) -> str:
    return "tools" if st.get("pending_call") else "decide"


async def approve_node(st: ResearchState) -> dict:
    pc = st["pending_call"]
    # interrupt 之前不做任何副作用：恢复时本节点会从头重跑
    resp = interrupt(
        {
            "kind": "tool_approval",
            "tool": pc["tool"],
            "step_id": pc["step_id"],
            "goal": pc["goal"],
            "args": json.loads(pc["args_json"] or "{}"),
        }
    )
    decision = (resp or {}).get("decision")
    if decision not in ("approve", "edit"):  # 未知值一律按拒绝处理（fail-safe）
        obs = Observation(
            step_id=pc["step_id"],
            tool=pc["tool"],
            ok=False,
            error="rejected_by_user：用户拒绝了该操作",
        )
        return {
            "pending_call": None,
            "observations": [obs.model_dump(mode="json")],
            "step_count": st.get("step_count", 0) + 1,
        }
    args_json = pc["args_json"]
    if decision == "edit" and resp.get("edited_args"):
        args_json = json.dumps(resp["edited_args"], ensure_ascii=False)  # 仍会经过 Pydantic 校验
    return {"pending_call": {**pc, "args_json": args_json, "approved": True}}
