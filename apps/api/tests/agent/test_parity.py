"""v0/v1 行为对齐测试（W11 Day40）。

用基于状态（而非调用顺序）的假 LLM，证明迁移 LangGraph 后工具序列与停止原因与 v0
一致。monkeypatch 打在 `steps` 模块上（v0 `loop_v0` 与 v1 `nodes` 都通过
`from app.agent import steps` 调用），`execute` 分别打在 `loop_v0` 与 `nodes` 上。

已知差异（写进 Day42 对比报告）：v1 在 decide 前做强制停止判断，达到上限时少一次
decider LLM 调用；故只比较工具序列与停止原因，不比较 token 数。
"""

import pytest

from app.agent import loop_v0, nodes, runner, steps
from app.agent.schemas import Decision, Finding, Plan, PlanStep, ResearchReport, ToolCallReq
from app.tools.registry import ToolResult

USAGE = {"tokens": 100, "cost_cny": 0.0}


def _plan(n: int = 3, tools: list[str] | None = None) -> Plan:
    tools = tools or [f"tool{i}" for i in range(1, n + 1)]
    return Plan(
        steps=[
            PlanStep(id=i, goal=f"目标 {i}", suggested_tool=tools[i - 1]) for i in range(1, n + 1)
        ]
    )


async def _collect(gen) -> list:
    return [e async for e in gen]


def _tool_sequence(events: list) -> list[str]:
    return [e.data["tool"] for e in events if e.type == "tool_call"]


def _stop_reason(events: list) -> str:
    return events[-1].data["stop_reason"]


async def _synthesize(s):
    r = ResearchReport(
        title="t",
        summary="s",
        findings=[Finding(claim="c")],
        conflicts=[],
        open_questions=[],
        sources=[],
    )
    return r, "# t\n", USAGE


async def _fake_execute(name, args, approved=False):
    return ToolResult(ok=True, content="ok")


# ===== 场景：基于状态的假 LLM =====


async def _plan_finish(s):
    return _plan(tools=["calculator", "kb_search", "web_search"]), USAGE


async def _choose_finish(s, step):
    return ToolCallReq(tool=step.suggested_tool, args_json='{"q": "x"}'), "", USAGE


async def _decide_finish(s):
    action = "finish" if len(s.observations) >= 2 else "continue"
    return Decision(action=action, reason="r"), USAGE


async def _plan_completed(s):
    return _plan(), USAGE


async def _choose_completed(s, step):
    return None, "无需工具", USAGE


async def _decide_completed(s):
    return Decision(action="continue", reason="继续"), USAGE


async def _choose_repeated(s, step):
    return ToolCallReq(tool="calculator", args_json='{"expression":"1+1"}'), "", USAGE


# 场景名 → (plan_step, choose_action, decide_step, 期望停止原因)
SCENARIOS = {
    "finish": (_plan_finish, _choose_finish, _decide_finish, "finish"),
    "plan_completed": (_plan_completed, _choose_completed, _decide_completed, "plan_completed"),
    "repeated_calls": (_plan_completed, _choose_repeated, _decide_completed, "repeated_calls"),
}


@pytest.fixture
def patch_steps(monkeypatch):
    def install(plan_step, choose_action, decide_step):
        monkeypatch.setattr(steps, "plan_step", plan_step)
        monkeypatch.setattr(steps, "choose_action", choose_action)
        monkeypatch.setattr(steps, "decide_step", decide_step)
        monkeypatch.setattr(steps, "synthesize", _synthesize)
        monkeypatch.setattr(loop_v0, "execute", _fake_execute)
        monkeypatch.setattr(nodes, "execute", _fake_execute)

    return install


@pytest.mark.asyncio
@pytest.mark.parametrize("name", list(SCENARIOS))
async def test_parity(patch_steps, name):
    plan_step, choose_action, decide_step, expected_stop = SCENARIOS[name]
    patch_steps(plan_step, choose_action, decide_step)

    v0_events = await _collect(loop_v0.run_events("对齐任务"))
    v1_events = await _collect(runner.run_v1_events("对齐任务", run_id="parity"))

    assert _tool_sequence(v0_events) == _tool_sequence(v1_events)
    assert _stop_reason(v0_events) == _stop_reason(v1_events) == expected_stop
