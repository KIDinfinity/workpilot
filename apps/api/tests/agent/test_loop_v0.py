"""loop_v0 停止条件单测：monkeypatch steps.*，不调真实 LLM。

对应 PLAN §3 第 4 条：finish / max_steps / token_budget / repeated_calls 四个停止条件。
loop_v0 通过 `steps.plan_step` 等模块属性调用（`from app.agent import steps`），
所以 monkeypatch 打在 `steps` 模块上即可生效（PLAN §10 强调过）。
"""

import pytest

from app.agent import loop_v0, steps
from app.agent.schemas import Decision, Finding, Plan, PlanStep, ResearchReport, ToolCallReq
from app.tools.registry import ToolResult

USAGE = {"tokens": 100, "cost_cny": 0.0}


def _plan(n: int = 6) -> Plan:
    return Plan(steps=[PlanStep(id=i, goal=f"目标 {i}") for i in range(1, n + 1)])


async def _collect(gen) -> list:
    return [e async for e in gen]


@pytest.fixture
def patch_steps(monkeypatch):
    def patch(name, fn):
        monkeypatch.setattr(steps, name, fn)

    async def plan_step(s):
        return _plan(), USAGE

    async def choose_action(s, step):
        return None, "无需工具", USAGE

    async def decide_step(s):
        return Decision(action="continue", reason="继续"), USAGE

    async def synthesize(s):
        r = ResearchReport(
            title="t", summary="s", findings=[Finding(claim="c")], conflicts=[],
            open_questions=[], sources=[],
        )
        return r, "# t\n", USAGE

    patch("plan_step", plan_step)
    patch("choose_action", choose_action)
    patch("decide_step", decide_step)
    patch("synthesize", synthesize)
    return patch


@pytest.mark.asyncio
async def test_finish(patch_steps):
    async def decide_finish(s):
        return Decision(action="finish", reason="信息足够"), USAGE

    patch_steps("decide_step", decide_finish)
    events = await _collect(loop_v0.run_events("任务"))
    assert events[-1].data["stop_reason"] == "finish"
    assert events[-1].data["steps"] == 1


@pytest.mark.asyncio
async def test_max_steps(patch_steps):
    events = await _collect(loop_v0.run_events("任务", max_steps=3))
    assert events[-1].data["stop_reason"] == "max_steps"


@pytest.mark.asyncio
async def test_token_budget(patch_steps):
    big = {"tokens": 10_000, "cost_cny": 0.0}

    async def choose_big(s, step):
        return None, "无需工具", big

    async def decide_big(s):
        return Decision(action="continue", reason="继续"), big

    patch_steps("choose_action", choose_big)
    patch_steps("decide_step", decide_big)
    events = await _collect(loop_v0.run_events("任务", token_budget=15_000))
    assert events[-1].data["stop_reason"] == "token_budget"


@pytest.mark.asyncio
async def test_repeated_calls(patch_steps, monkeypatch):
    async def choose_same(s, step):
        return ToolCallReq(tool="calculator", args_json='{"expression":"1+1"}'), "", USAGE

    calls: list[str] = []

    async def fake_execute(name, args):
        calls.append(name)
        return ToolResult(ok=True, content="2")

    patch_steps("choose_action", choose_same)
    monkeypatch.setattr(loop_v0, "execute", fake_execute)

    events = await _collect(loop_v0.run_events("任务"))
    assert events[-1].data["stop_reason"] == "repeated_calls"
    assert len(calls) == 1  # 首次执行，后续被重复调用检测拦截
