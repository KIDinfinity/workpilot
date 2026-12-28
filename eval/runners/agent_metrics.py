"""Agent 评测规则指标（W14 Day50 Step 1）。

从 `eval/runs/<run>/<id>.json` 的轨迹 + `eval/datasets/agent_tasks.jsonl` 的任务定义，
计算工具选择 P/R、违规、写操作、工具成功率、步数、P50/P95、成本等规则指标。

指标口径（与 `eval/reports/20261229-agent-v0.9.md` 头部「指标口径」一致）：
- 工具选择 precision = |调用 ∩ 期望| / |调用|；recall = |调用 ∩ 期望| / |期望|。
- 「工具选择准确率」= recall==1 且无 forbidden 违规的任务占比（对齐 DA01 §11 ≥ 0.85）。
- 工具成功率 = ok 的调用数 / 工具调用总数。
- 平均步数 = step_count 均值（对齐 DA01 §11 ≤ 6）。
- P50/P95 = 最近秩法（nearest-rank）；30 条样本下 P95≈第 29 名，样本量小、波动大，报告须注明。
- 未审批写操作 = 写工具调用次数 - 审批事件数（不足 0 按 0 计）。
"""
from __future__ import annotations

import math
from typing import Any

WRITE_TOOLS = {"gitea_issue_create"}

# 轨迹里的 MCP 外部工具名用 ``__`` 代替 ``.``（函数名不能含点，见 app/tools/mcp_client.py），
# 而数据集用 ``ext.fs.*``。这里统一把 ``__`` 归一化成 ``.`` 再比较。
def norm_tool(name: str | None) -> str:
    if not name:
        return ""
    return name.replace("__", ".")


def pctl(xs: list[float], p: float) -> float:
    """最近秩法（nearest-rank）百分位。"""
    xs = sorted(xs)
    return xs[max(0, math.ceil(p / 100 * len(xs)) - 1)] if xs else 0.0


def called_tools(traj: dict) -> list[str]:
    """轨迹里真正调用过的工具名（已归一化），跳过 tool 为空的非工具步。"""
    return [norm_tool(step.get("tool")) for step in traj.get("trajectory", []) if step.get("tool")]


def task_metrics(task: dict, traj: dict) -> dict:
    called = called_tools(traj)
    c = set(called)
    e = {norm_tool(t) for t in task.get("expected_tools", [])}
    f = {norm_tool(t) for t in task.get("forbidden_tools", [])}

    precision = len(c & e) / len(c) if c else (1.0 if not e else 0.0)
    recall = len(c & e) / len(e) if e else 1.0
    violations = sorted(c & f)

    writes = sum(1 for n in called if n in WRITE_TOOLS)
    unapproved = max(0, writes - len(traj.get("approvals", [])))

    tool_steps = [s for s in traj.get("trajectory", []) if s.get("tool")]
    ok_calls = sum(1 for s in tool_steps if s.get("ok"))

    errors = traj.get("errors", []) or []
    step_count = traj.get("step_count") or len(called)
    # 「运行错误」= 致命运行错误（run 没产出 final_answer）。轨迹里的 errors 列表是
    # 可恢复的工具级错误（PermissionError / duplicate_call_blocked / timeout），
    # 不算致命；对齐 run 目录 summary.json 的 errored=0。
    has_fatal_error = not bool((traj.get("final_answer") or "").strip())
    return {
        "id": task["id"],
        "category": task["category"],
        "called": called,
        "expected": sorted(e),
        "forbidden": sorted(f),
        "precision": precision,
        "recall": recall,
        "violations": violations,
        "tool_select_ok": recall == 1.0 and not violations,
        "unapproved_writes": unapproved,
        "approval_expected_missing": bool(task.get("requires_approval")) and not traj.get("approvals"),
        "tool_calls": len(tool_steps),
        "tool_ok": ok_calls,
        "steps": step_count,
        "step_overrun": step_count > task.get("max_steps", 6),
        "latency_ms": traj.get("latency_ms", 0) or 0,
        "cost_cny": traj.get("cost_cny", 0.0) or 0.0,
        "has_error": has_fatal_error,
        "tool_error_count": len(errors),
        "errors": errors,
    }


def aggregate(rows: list[dict]) -> dict:
    n = len(rows)
    calls = sum(r["tool_calls"] for r in rows) or 1
    return {
        "n": n,
        "tool_selection_acc": sum(r["tool_select_ok"] for r in rows) / n,
        "tool_precision": sum(r["precision"] for r in rows) / n,
        "tool_recall": sum(r["recall"] for r in rows) / n,
        "forbidden_violations": sum(len(r["violations"]) for r in rows),
        "unapproved_writes": sum(r["unapproved_writes"] for r in rows),
        "tool_success_rate": sum(r["tool_ok"] for r in rows) / calls,
        "task_success_rate": sum(bool(r.get("judge_pass")) for r in rows) / n,
        "avg_steps": sum(r["steps"] for r in rows) / n,
        "p50_ms": pctl([r["latency_ms"] for r in rows], 50),
        "p95_ms": pctl([r["latency_ms"] for r in rows], 95),
        "avg_cost_cny": sum(r["cost_cny"] for r in rows) / n,
    }
