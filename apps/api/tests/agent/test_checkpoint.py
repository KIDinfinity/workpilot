"""Day41 Step5：checkpoint 断点续跑测试。

用 tmp_path 下的 sqlite 文件，`interrupt_before=["decide"]` 跑到第一次中断，
断言 `snap.next == ("decide",)`，再用新的 graph 实例（同 db、不带 interrupt）
以 `None` 输入续跑，断言最终 state 有 `report`。
"""

import pytest
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agent import nodes, steps
from app.agent.graph import build_graph
from app.agent.schemas import Decision, Finding, Plan, PlanStep, ResearchReport, ToolCallReq
from app.agent.state import initial_state
from app.tools.registry import ToolResult

USAGE = {"tokens": 100, "cost_cny": 0.0}


def _plan() -> Plan:
    return Plan(steps=[PlanStep(id=1, goal="g1", suggested_tool="calculator")])


async def _plan_step(s):
    return _plan(), USAGE


async def _choose(s, step):
    return ToolCallReq(tool=step.suggested_tool, args_json="{}"), "", USAGE


async def _decide(s):
    return Decision(action="finish", reason="r"), USAGE


async def _synthesize(s):
    r = ResearchReport(
        title="t", summary="s", findings=[Finding(claim="c")],
        conflicts=[], open_questions=[], sources=[],
    )
    return r, "# t\n", USAGE


async def _fake_execute(name, args, approved=False):
    return ToolResult(ok=True, content="ok")


@pytest.fixture
def patch_steps(monkeypatch):
    monkeypatch.setattr(steps, "plan_step", _plan_step)
    monkeypatch.setattr(steps, "choose_action", _choose)
    monkeypatch.setattr(steps, "decide_step", _decide)
    monkeypatch.setattr(steps, "synthesize", _synthesize)
    monkeypatch.setattr(nodes, "execute", _fake_execute)


async def test_checkpoint_resume(tmp_path, patch_steps):
    db = str(tmp_path / "ckpt.sqlite")
    config = {"configurable": {"thread_id": "t1"}}

    # 第一次：interrupt_before=["decide"]，跑到 decide 前停下
    async with AsyncSqliteSaver.from_conn_string(db) as saver:
        graph = build_graph(checkpointer=saver, interrupt_before=["decide"])
        async for _ in graph.astream(initial_state("任务"), config, stream_mode="updates"):
            pass
        snap = await graph.aget_state(config)

    assert snap is not None
    assert snap.next == ("decide",)

    # 第二次：新 graph 实例（同 db、不带 interrupt），None 输入从 checkpoint 续跑
    async with AsyncSqliteSaver.from_conn_string(db) as saver:
        graph2 = build_graph(checkpointer=saver)
        final = await graph2.ainvoke(None, config)

    assert final.get("report") is not None
    assert final["report"]["markdown"] == "# t\n"
