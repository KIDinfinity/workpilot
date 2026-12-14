"""Day43 Step5：会话记忆测试（追问可见历史 / 单轮字段重置 / 超阈值压缩）。

用 tmp_path 下的 AsyncSqliteSaver，monkeypatch `steps.*` 为假函数，`nodes.execute` 为
假工具，避免真实 LLM / 工具调用。三个用例对应验收对齐第 3 条的最后三项。

- 追问可见历史：假 synthesize 第 1 轮返回含「第二点」的 Markdown，第 2 轮假 plan_step
  记录到的 `s.history` 必须包含「第二点」。
- 单轮字段重置：第 1 轮 2 条观察、第 2 轮 1 条，第 2 轮结束 observations 长度必须为 1、
  step_count 为 1（`resettable_add` 收到 None 清空）。
- 超阈值压缩：把 HISTORY_TOKEN_BUDGET 压到 50、summarize_text 替换为返回「摘要X」，
  连跑 4 轮后 summary == "摘要X" 且 messages 长度 <= KEEP_LAST + 1。
"""

import pytest
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agent import context, nodes, steps
from app.agent.graph import build_graph
from app.agent.schemas import (
    Decision,
    Finding,
    Plan,
    PlanStep,
    ResearchReport,
    ToolCallReq,
)
from app.agent.state import new_turn_input
from app.tools.registry import ToolResult

USAGE = {"tokens": 100, "cost_cny": 0.0}
REPORT_MD = "## 发现\n1. A\n2. 第二点：向量索引用 HNSW"


def _report() -> ResearchReport:
    return ResearchReport(
        title="t", summary="s", findings=[Finding(claim="c")],
        conflicts=[], open_questions=[], sources=[],
    )


def _make_fakes(history_log, plan_steps):
    async def plan_step(s):
        history_log.append(s.history)
        n = plan_steps[len(history_log) - 1]
        return (
            Plan(steps=[PlanStep(id=i, goal=f"g{i}", suggested_tool="calculator") for i in range(1, n + 1)]),
            USAGE,
        )

    async def choose_action(s, step):
        return ToolCallReq(tool="calculator", args_json='{"expression":"1+1"}'), "", USAGE

    async def decide_step(s):
        return Decision(action="continue", reason="r"), USAGE

    async def synthesize(s):
        return _report(), REPORT_MD, USAGE

    return plan_step, choose_action, decide_step, synthesize


async def _fake_execute(name, args, approved=False):
    return ToolResult(ok=True, content="ok")


async def _fake_summarize(old_summary, msgs):
    return "摘要X"


@pytest.fixture
def patch(monkeypatch):
    def install(history_log, plan_steps):
        plan_step, choose_action, decide_step, synthesize = _make_fakes(history_log, plan_steps)
        monkeypatch.setattr(steps, "plan_step", plan_step)
        monkeypatch.setattr(steps, "choose_action", choose_action)
        monkeypatch.setattr(steps, "decide_step", decide_step)
        monkeypatch.setattr(steps, "synthesize", synthesize)
        monkeypatch.setattr(nodes, "execute", _fake_execute)

    return install


async def _run_round(graph, task, thread_id):
    config = {"configurable": {"thread_id": thread_id}}
    async for _ in graph.astream(new_turn_input(task), config, stream_mode="updates"):
        pass


async def test_followup_sees_previous_report(tmp_path, patch):
    history_log = []
    patch(history_log, plan_steps=[1, 1])
    db = str(tmp_path / "conv.sqlite")
    async with AsyncSqliteSaver.from_conn_string(db) as saver:
        graph = build_graph(checkpointer=saver)
        await _run_round(graph, "第一轮调研任务", "c1")
        await _run_round(graph, "把第二点展开", "c1")

    assert len(history_log) == 2
    assert history_log[0] == "（无）"
    assert "第二点：向量索引用 HNSW" in history_log[1]


async def test_turn_fields_reset(tmp_path, patch):
    history_log = []
    patch(history_log, plan_steps=[2, 1])  # 第 1 轮 2 步 → 2 条观察；第 2 轮 1 步 → 1 条观察
    db = str(tmp_path / "reset.sqlite")
    async with AsyncSqliteSaver.from_conn_string(db) as saver:
        graph = build_graph(checkpointer=saver)
        await _run_round(graph, "第一轮任务", "c1")
        await _run_round(graph, "第二轮任务", "c1")
        snap = await graph.aget_state({"configurable": {"thread_id": "c1"}})

    st = snap.values
    assert len(st["observations"]) == 1
    assert st["step_count"] == 1


async def test_compression(tmp_path, patch, monkeypatch):
    history_log = []
    patch(history_log, plan_steps=[1, 1, 1, 1])
    monkeypatch.setattr(context, "HISTORY_TOKEN_BUDGET", 50)
    monkeypatch.setattr(context, "summarize_text", _fake_summarize)
    db = str(tmp_path / "comp.sqlite")
    async with AsyncSqliteSaver.from_conn_string(db) as saver:
        graph = build_graph(checkpointer=saver)
        for i in range(4):
            await _run_round(graph, f"任务{i}", "c1")
        snap = await graph.aget_state({"configurable": {"thread_id": "c1"}})

    st = snap.values
    assert st["summary"] == "摘要X"
    assert len(st["messages"]) <= context.KEEP_LAST + 1
