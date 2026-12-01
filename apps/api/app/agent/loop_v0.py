"""手写 plan → act → observe 循环 v0。

规划 → 逐步选工具执行 → 观察 → 决策（continue / replan / finish），带 4 个停止条件：
finish 决策、max_steps、token 预算、重复调用检测；另有 max_replans 上限。

v0 刻意不引入框架，为 W11 迁移 LangGraph 提供对照组与指标基线。
"""

from __future__ import annotations

import itertools
import uuid
from collections.abc import AsyncIterator

from app.agent import steps
from app.agent.schemas import AgentEvent, AgentState, Observation
from app.tools.registry import execute


async def run_events(
    task: str,
    *,
    run_id: str | None = None,
    max_steps: int = 8,
    token_budget: int = 30_000,
    max_replans: int = 2,
) -> AsyncIterator[AgentEvent]:
    run_id = run_id or uuid.uuid4().hex
    seq = itertools.count(1)
    s = AgentState(task=task)

    def ev(type_: str, data: dict | None = None, usage: dict | None = None) -> AgentEvent:
        if usage:
            s.tokens_used += int(usage["tokens"])
            s.cost_cny += usage["cost_cny"]
        return AgentEvent(
            type=type_, run_id=run_id, seq=next(seq), data=data or {}, usage=usage
        )

    s.plan, u = await steps.plan_step(s)
    yield ev("plan", s.plan.model_dump(), u)

    while True:
        if s.current >= len(s.plan.steps):
            s.stop_reason = "plan_completed"
            break
        if s.step_count >= max_steps:
            s.stop_reason = "max_steps"
            break
        if s.tokens_used >= token_budget:
            s.stop_reason = "token_budget"
            break

        step = s.plan.steps[s.current]
        yield ev("step_start", {"step_id": step.id, "goal": step.goal})

        call, thought, u = await steps.choose_action(s, step)
        if call is None:
            obs = Observation(step_id=step.id, ok=True, content=thought)
        else:
            k = call.key()
            s.seen_calls[k] = s.seen_calls.get(k, 0) + 1
            yield ev("tool_call", {"step_id": step.id, "tool": call.tool, "args": call.args_json}, u)
            u = None
            if s.seen_calls[k] > 1:
                # 首次重复：拦截并给模型一次改正机会；累计两次才停（见 §10 解释）。
                obs = Observation(
                    step_id=step.id,
                    tool=call.tool,
                    ok=False,
                    error="duplicate_call_blocked：相同工具和参数已调用过，请换参数或换工具",
                )
            else:
                r = await execute(call.tool, call.args_json)
                obs = Observation(
                    step_id=step.id,
                    tool=call.tool,
                    ok=r.ok,
                    content=r.content,
                    error=r.error,
                    latency_ms=r.latency_ms,
                    sources=r.sources,
                )

        s.observations.append(obs)
        s.step_count += 1
        yield ev(
            "tool_result",
            {
                "step_id": step.id,
                "tool": obs.tool,
                "ok": obs.ok,
                "error": obs.error,
                "preview": obs.content[:300],
                "latency_ms": obs.latency_ms,
            },
            u,
        )

        if sum(v - 1 for v in s.seen_calls.values()) >= 2:
            s.stop_reason = "repeated_calls"
            break

        d, u = await steps.decide_step(s)
        yield ev("decision", d.model_dump(), u)
        if d.action == "finish":
            s.stop_reason = "finish"
            break
        if d.action == "replan" and s.replans < max_replans:
            s.replans += 1
            s.plan, u = await steps.plan_step(s)
            s.current = 0
            yield ev("plan", s.plan.model_dump() | {"replan": s.replans}, u)
        else:
            # replan 超上限时退化为 continue，顺序执行剩余步骤直至停止。
            s.current += 1

    # 即使超预算 / 超步数也再给一次结构化报告：返回「部分结论」而非空白。
    report_obj, markdown, u = await steps.synthesize(s)
    yield ev("report", {"report": report_obj.model_dump(), "markdown": markdown}, u)
    yield ev(
        "done",
        {
            "stop_reason": s.stop_reason,
            "steps": s.step_count,
            "tokens": s.tokens_used,
            "cost_cny": round(s.cost_cny, 4),
        },
    )
