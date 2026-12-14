"""Day41 Step5：故障注入测试（重试 / 快速失败 / 工具超时）。

三个用例分别验证：
1. 工具超时被优雅转成 ok=False 观察，run 继续到 report / done。
2. 节点级 RetryPolicy 对瞬时错误（ValueError）重试一次后成功。
3. LLMUnavailable 快速失败：不被 RetryPolicy 重试，异常直接抛出。
"""

import asyncio

import pytest

from app.agent import nodes, runner, steps
from app.agent.schemas import Decision, Finding, Plan, PlanStep, ResearchReport, ToolCallReq
from app.llm.gateway import LLMUnavailable
from app.tools import registry
from app.tools.registry import ToolResult, register

USAGE = {"tokens": 100, "cost_cny": 0.0}


@pytest.fixture
def slow_tool():
    # 临时工具：真实走 execute 的 asyncio.wait_for 超时路径（0.05s 超时，内部睡 1s）。
    # 用 fixture 注册并在结束后清理，避免污染全局 _REGISTRY 影响其他用例。
    @register(name="_slow_test", description="", timeout_s=0.05)
    async def _slow_test(args):
        await asyncio.sleep(1)
        return "done"

    yield
    registry._REGISTRY.pop("_slow_test", None)


def _plan_2steps() -> Plan:
    return Plan(
        steps=[
            PlanStep(id=1, goal="g1", suggested_tool="_slow_test"),
            PlanStep(id=2, goal="g2", suggested_tool="calculator"),
        ]
    )


async def _plan(s):
    return _plan_2steps(), USAGE


async def _synthesize(s):
    r = ResearchReport(
        title="t", summary="s", findings=[Finding(claim="c")],
        conflicts=[], open_questions=[], sources=[],
    )
    return r, "# t\n", USAGE


async def _fake_execute(name, args, approved=False):
    return ToolResult(ok=True, content="ok")


async def _collect(gen):
    return [e async for e in gen]


# ===== 1. 工具超时优雅降级 =====


async def test_tool_timeout_graceful(slow_tool, monkeypatch):
    monkeypatch.setattr(steps, "plan_step", _plan)
    monkeypatch.setattr(steps, "synthesize", _synthesize)

    calls = {"n": 0}

    async def _choose(s, step):
        calls["n"] += 1
        tool = "_slow_test" if calls["n"] == 1 else "calculator"
        return ToolCallReq(tool=tool, args_json="{}"), "", USAGE

    async def _decide(s):
        action = "finish" if len(s.observations) >= 2 else "continue"
        return Decision(action=action, reason="r"), USAGE

    monkeypatch.setattr(steps, "choose_action", _choose)
    monkeypatch.setattr(steps, "decide_step", _decide)
    # 不 patch nodes.execute：让 _slow_test 走真实超时路径

    events = await _collect(runner.run_v1_events("任务", run_id="fault_timeout"))

    types = [e.type for e in events]
    assert "done" in types and "report" in types

    slow = [e for e in events if e.type == "tool_result" and e.data["tool"] == "_slow_test"]
    assert slow and not slow[0].data["ok"]
    assert "timeout" in slow[0].data["error"]


# ===== 2. 节点级重试一次后成功 =====


async def test_node_retry_once(monkeypatch):
    monkeypatch.setattr(steps, "plan_step", _plan)
    monkeypatch.setattr(steps, "synthesize", _synthesize)
    monkeypatch.setattr(nodes, "execute", _fake_execute)

    async def _choose(s, step):
        return ToolCallReq(tool=step.suggested_tool, args_json="{}"), "", USAGE

    calls = {"n": 0}

    async def _decide_flaky(s):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValueError("bad json")
        return Decision(action="finish", reason="r"), USAGE

    monkeypatch.setattr(steps, "choose_action", _choose)
    monkeypatch.setattr(steps, "decide_step", _decide_flaky)

    events = await _collect(runner.run_v1_events("任务", run_id="fault_retry"))

    assert events[-1].type == "done"
    assert calls["n"] == 2  # 第 1 次抛 ValueError 被 RetryPolicy 重试，第 2 次成功


# ===== 3. LLMUnavailable 快速失败（不重试） =====


async def test_llm_unavailable_fails_fast(monkeypatch):
    calls = {"n": 0}

    async def _plan_unavailable(s):
        calls["n"] += 1
        raise LLMUnavailable()

    monkeypatch.setattr(steps, "plan_step", _plan_unavailable)

    async def _run():
        return [e async for e in runner.run_v1_events("任务", run_id="fault_fast")]

    with pytest.raises(LLMUnavailable):
        await asyncio.wait_for(_run(), timeout=5)
    assert calls["n"] == 1  # RetryPolicy 对 LLMUnavailable 返回 False，不重试
