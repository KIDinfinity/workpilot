"""LangGraph 节点（W11 Day40）。

5 个节点均为 `async def`，只做「state ⇄ AgentState 转换 + 调 steps.*」，不复制业务
逻辑。停止逻辑集中在 `decide_node`，router 只读 `decision.action`——「判断」与「路由」
分离，图结构保持干净。
"""

import logging

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from app.agent import memory, steps
from app.agent.memory import MemoryExtraction, WRITE_THRESHOLD
from app.agent.schemas import Observation, ToolCallReq
from app.agent.state import ResearchState, add_usage, to_agent_state
from app.llm.prompts import load_prompt
from app.llm.structured import generate_structured_with_usage
from app.security.redact import redact
from app.tools.registry import execute

log = logging.getLogger(__name__)

MAX_STEPS, TOKEN_BUDGET, MAX_REPLANS = 8, 30_000, 2


async def plan_node(st: ResearchState) -> dict:
    plan, u = await steps.plan_step(to_agent_state(st))
    replans = st.get("replans", 0) + (1 if st.get("plan") else 0)
    return {"plan": plan.model_dump(), "current_step": 0, "replans": replans, **add_usage(st, u)}


async def act_node(st: ResearchState) -> dict:
    s = to_agent_state(st)
    step = s.plan.steps[s.current]
    call, thought, u = await steps.choose_action(s, step)
    pc = {
        "step_id": step.id,
        "goal": step.goal,
        "tool": call.tool if call else None,
        "args_json": call.args_json if call else "{}",
        "thought": thought,
    }
    return {"pending_call": pc, **add_usage(st, u)}


async def tools_node(st: ResearchState) -> dict:
    pc = st["pending_call"]
    seen = dict(st.get("seen_calls", {}))
    if pc["tool"] is None:
        obs = Observation(step_id=pc["step_id"], ok=True, content=pc["thought"])
    else:
        k = ToolCallReq(tool=pc["tool"], args_json=pc["args_json"]).key()
        seen[k] = seen.get(k, 0) + 1
        if seen[k] > 1:
            obs = Observation(
                step_id=pc["step_id"],
                tool=pc["tool"],
                ok=False,
                error="duplicate_call_blocked：相同工具和参数已调用过，请换参数或换工具",
            )
        else:
            r = await execute(pc["tool"], pc["args_json"], approved=pc.get("approved", False))
            obs = Observation(
                step_id=pc["step_id"],
                tool=pc["tool"],
                ok=r.ok,
                content=r.content,
                error=r.error,
                latency_ms=r.latency_ms,
                sources=r.sources,
            )
    # 失败时额外把错误写进 errors，供 decider / 上层感知（观察里已有，这里方便聚合）
    errors = [f"{pc['tool']}: {obs.error}"] if (not obs.ok and obs.error) else []
    return {
        "observations": [obs.model_dump(mode="json")],
        "errors": errors,
        "step_count": st.get("step_count", 0) + 1,
        "seen_calls": seen,
        "pending_call": None,
        "last_usage": None,
    }


def _forced_stop(st: ResearchState) -> str | None:
    if sum(v - 1 for v in st.get("seen_calls", {}).values()) >= 2:
        return "repeated_calls"
    if st.get("step_count", 0) >= MAX_STEPS:
        return "max_steps"
    if st.get("tokens_used", 0) >= TOKEN_BUDGET:
        return "token_budget"
    return None


async def decide_node(st: ResearchState) -> dict:
    if stop := _forced_stop(st):
        return {
            "decision": {"action": "finish", "reason": stop},
            "stop_reason": stop,
            "last_usage": None,
        }
    d, u = await steps.decide_step(to_agent_state(st))
    action, stop = d.action, None
    if action == "replan" and st.get("replans", 0) >= MAX_REPLANS:
        action = "continue"
    if action == "continue" and st["current_step"] + 1 >= len(st["plan"]["steps"]):
        action, stop = "finish", "plan_completed"
    upd = {"decision": {"action": action, "reason": d.reason}, **add_usage(st, u)}
    if action == "continue":
        upd["current_step"] = st["current_step"] + 1
    if action == "finish":
        upd["stop_reason"] = stop or "finish"
    return upd


async def synthesize_node(st: ResearchState) -> dict:
    r, md, u = await steps.synthesize(to_agent_state(st))
    return {
        "report": {"report": r.model_dump(mode="json"), "markdown": md},
        "messages": [AIMessage(content=md)],  # 报告作为最终回答追加进会话历史
        **add_usage(st, u),
    }


async def recall_node(st: ResearchState) -> dict:
    """plan 前检索长期记忆：top3 相似记忆 + 最多 2 条常驻偏好，注入后续提示词。

    记忆是增强功能，store 未初始化（如纯单测环境）时静默降级为空，不影响主流程。
    """
    try:
        store = memory.get_store()
    except RuntimeError:
        return {"memories": []}
    sims = await store.search(st["task"], k=3)
    prefs = await store.preferences(k=2)
    seen, merged = set(), []
    for m in prefs + sims:
        if m["id"] not in seen:
            seen.add(m["id"])
            merged.append(f"[{m['type']}] {m['text']}")
    return {"memories": merged[:5]}


async def remember_node(st: ResearchState, config: RunnableConfig) -> dict:
    """运行结束后从「用户消息」抽取值得记住的内容并写入，失败不影响报告。

    只从用户任务文本抽取（不看 observations / 报告），避免从不可信来源「记忆投毒」；
    抽取 + 写入包在 try/except 里，记忆是增强功能，不能影响主流程。
    """
    try:
        store = memory.get_store()
    except RuntimeError:
        return {}
    try:
        user_text = redact(st["task"])
        ext, _ = await generate_structured_with_usage(
            MemoryExtraction,
            [
                {"role": "system", "content": load_prompt("memory_extractor.v1").body},
                {"role": "user", "content": f"用户本轮消息：\n{user_text}"},
            ],
            gw=steps.gateway,
        )
        run_id = config["configurable"].get("run_id", "")
        writes = [
            await store.upsert(c, run_id) for c in ext.memories if c.importance >= WRITE_THRESHOLD
        ]
        return {"memory_writes": [{"id": i, "action": a} for i, a in writes]}
    except Exception:
        log.exception("remember node failed")
        return {}
