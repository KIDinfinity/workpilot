"""Day45：写工具人工审批（HITL）核心测试。

验证「未批准绝不写」的两道闸：
1. 图结构闸：写工具经 `interrupt()` 暂停，`snap.next == ("approve",)`；拒绝/未知决策不写。
2. 执行层闸：`execute(..., approved=False)` 对写工具直接返回 `approval_required`。

fixture 用 monkeypatch 假掉 plan/choose/decide/synthesize，让图单步直达 `gitea_issue_create`；
memory store 未初始化（raise RuntimeError）使 recall/remember 静默降级，无需真实 LLM / Qdrant。
"""

import json

import httpx
import pytest
import respx
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command
from pydantic import SecretStr

from app.agent import memory, steps
from app.agent.graph import build_graph
from app.agent.schemas import Decision, Finding, Plan, PlanStep, ResearchReport, ToolCallReq
from app.agent.state import new_turn_input
from app.core.config import settings
from app.tools.registry import execute

USAGE = {"tokens": 100, "cost_cny": 0.0}
ISSUES = "http://localhost:3000/api/v1/repos/me/sandbox-issues/issues"
CREATED = {"number": 1, "html_url": "http://localhost:3000/me/sandbox-issues/issues/1"}


def _plan() -> Plan:
    return Plan(steps=[PlanStep(id=1, goal="把待确认问题建成 issue", suggested_tool="gitea_issue_create")])


async def _plan_step(s):
    return _plan(), USAGE


async def _choose(s, step):
    return ToolCallReq(tool=step.suggested_tool, args_json='{"title":"待确认的问题"}'), "", USAGE


async def _decide(s):
    return Decision(action="finish", reason="r"), USAGE


async def _synthesize(s):
    r = ResearchReport(
        title="t", summary="s", findings=[Finding(claim="c")],
        conflicts=[], open_questions=[], sources=[],
    )
    return r, "# t\n", USAGE


def _no_store():
    raise RuntimeError("memory store not initialized")


@pytest.fixture
def fake_agent(monkeypatch):
    monkeypatch.setattr(steps, "plan_step", _plan_step)
    monkeypatch.setattr(steps, "choose_action", _choose)
    monkeypatch.setattr(steps, "decide_step", _decide)
    monkeypatch.setattr(steps, "synthesize", _synthesize)
    monkeypatch.setattr(memory, "get_store", _no_store)
    monkeypatch.setattr(settings, "gitea_sandbox_repo", "me/sandbox-issues")
    monkeypatch.setattr(settings, "gitea_write_token", SecretStr("w-token"))


def _cfg(tid: str, rid: str) -> dict:
    return {"configurable": {"thread_id": tid, "run_id": rid}, "recursion_limit": 60}


@respx.mock
async def test_no_write_until_approved(fake_agent, tmp_path):
    route = respx.post(ISSUES).mock(return_value=httpx.Response(201, json=CREATED))
    async with AsyncSqliteSaver.from_conn_string(str(tmp_path / "cp.sqlite")) as saver:
        graph = build_graph(checkpointer=saver)
        cfg = _cfg("t1", "r1")
        await graph.ainvoke(new_turn_input("把待确认问题建成 issue"), cfg)
        assert (await graph.aget_state(cfg)).next == ("approve",)
        assert route.call_count == 0  # 中断时：0
        await graph.ainvoke(Command(resume={"decision": "reject"}), cfg)
        assert route.call_count == 0  # 拒绝后：0


@respx.mock
async def test_write_once_after_approve_with_edit(fake_agent, tmp_path):
    route = respx.post(ISSUES).mock(return_value=httpx.Response(201, json=CREATED))
    async with AsyncSqliteSaver.from_conn_string(str(tmp_path / "cp.sqlite")) as saver:
        graph = build_graph(checkpointer=saver)
        cfg = _cfg("t2", "r2")
        await graph.ainvoke(new_turn_input("建 issue"), cfg)
        await graph.ainvoke(Command(resume={"decision": "edit", "edited_args": {"title": "改过的标题"}}), cfg)
        assert route.call_count == 1
        assert json.loads(route.calls.last.request.content)["title"] == "改过的标题"


@respx.mock
async def test_execute_gate(fake_agent):
    route = respx.post(ISSUES).mock(return_value=httpx.Response(201, json=CREATED))
    r = await execute("gitea_issue_create", '{"title":"abcd"}')
    assert not r.ok
    assert r.error == "approval_required"
    assert route.call_count == 0


@respx.mock
async def test_unknown_decision_is_reject(fake_agent, tmp_path):
    route = respx.post(ISSUES).mock(return_value=httpx.Response(201, json=CREATED))
    async with AsyncSqliteSaver.from_conn_string(str(tmp_path / "cp.sqlite")) as saver:
        graph = build_graph(checkpointer=saver)
        cfg = _cfg("t3", "r3")
        await graph.ainvoke(new_turn_input("建 issue"), cfg)
        await graph.ainvoke(Command(resume={"decision": "yes"}), cfg)
        assert route.call_count == 0
