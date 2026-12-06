"""v1 事件适配（W11 Day40）。

把 LangGraph `stream_mode="updates"` 的节点增量映射为与 v0 同构的 SSE 事件。
每个 `updates_to_events(node, upd)` 返回 `(type_, data, usage)` 三元组，由
`runner.run_v1_events` 包成 `AgentEvent`。

| 节点 update | 产出事件 |
| ----------- | -------- |
| plan        | `plan`（data = plan，replans>0 时带 `replan`） |
| act         | `step_start`；若 `pending_call.tool` 非空再加 `tool_call`（usage 挂这里） |
| tools       | `tool_result`（取 `observations[-1]`） |
| decide      | `decision` |
| synthesize  | `report` |
"""

from collections.abc import Iterable

from app.agent.state import ResearchState


def _plan_events(upd: dict) -> Iterable[tuple[str, dict, dict | None]]:
    data = dict(upd["plan"])
    if upd.get("replans"):
        data["replan"] = upd["replans"]
    yield "plan", data, upd.get("last_usage")


def _act_events(upd: dict) -> Iterable[tuple[str, dict, dict | None]]:
    pc = upd["pending_call"]
    yield "step_start", {"step_id": pc["step_id"], "goal": pc["goal"]}, None
    if pc["tool"] is not None:
        yield (
            "tool_call",
            {"step_id": pc["step_id"], "tool": pc["tool"], "args": pc["args_json"]},
            upd.get("last_usage"),
        )


def _tools_events(upd: dict) -> Iterable[tuple[str, dict, dict | None]]:
    obs = upd["observations"][-1]
    yield "tool_result", {
        "step_id": obs["step_id"],
        "tool": obs["tool"],
        "ok": obs["ok"],
        "error": obs["error"],
        "preview": (obs["content"] or "")[:300],
        "latency_ms": obs["latency_ms"],
    }, None


def _decide_events(upd: dict) -> Iterable[tuple[str, dict, dict | None]]:
    yield "decision", upd["decision"], upd.get("last_usage")


def _synthesize_events(upd: dict) -> Iterable[tuple[str, dict, dict | None]]:
    yield "report", upd["report"], upd.get("last_usage")


_NODES = {
    "plan": _plan_events,
    "act": _act_events,
    "tools": _tools_events,
    "decide": _decide_events,
    "synthesize": _synthesize_events,
}


def updates_to_events(node: str, upd: ResearchState) -> list[tuple[str, dict, dict | None]]:
    fn = _NODES.get(node)
    return list(fn(upd)) if fn else []
