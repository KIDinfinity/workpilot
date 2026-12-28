"""Agent 任务评测运行器（W14 Day49）。

逐个跑 `eval/datasets/agent_tasks.jsonl` 里的任务，自动批准写工具审批（interrupt），
把每条任务的一次完整轨迹（工具名 / 参数 / 结果 / 是否成功 / 审批 / tokens / cost /
latency / 最终回答）落盘为 `eval/runs/<run>/<id>.json`，并生成汇总 `summary.json`。

关键约束（跑之前设好环境变量，再导入 app，确保配置生效）：
- `LLM_TEMPERATURE=0`：评测要求确定性。
- `TOOLS_WRITE_MODE=mock`：写工具只产出 mock 结果、不落库、不发 HTTP，评测不产生副作用。

用法（仓库根目录或 apps/api 下均可，路径基于本文件解析）:
    cd apps/api && PYTHONPATH=. uv run python ../../eval/runners/run_agent_eval.py --limit 5
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# --- 必须在导入 app 之前设置，保证 Settings 读到评测专用值 ---
os.environ.setdefault("LLM_TEMPERATURE", "0")
os.environ.setdefault("TOOLS_WRITE_MODE", "mock")
# 默认把 ext.fs.*（MCP 只读工具）指向本地公开样例，供 multi_tool 任务读取 runbook/README
os.environ.setdefault("MCP_FS_ROOT", str(REPO_ROOT / "data/sample/public-docs"))

from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from langgraph.types import Command  # noqa: E402

from app.agent.graph import build_graph  # noqa: E402
from app.agent.state import new_turn_input  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.logging import request_id_var  # noqa: E402

DEFAULT_DATASET = REPO_ROOT / "eval/datasets/agent_tasks.jsonl"
RUNS_DIR = REPO_ROOT / "eval/runs"

MAX_AUTO_APPROVALS = 8  # 单任务审批次数上限，防止 approve 死循环


def load_tasks(path: Path) -> list[dict]:
    tasks = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                tasks.append(json.loads(line))
    return tasks


def build_task_text(task: dict) -> str:
    """把任务文本与数据集的 forbidden_tools 约束拼在一起交给 Agent。

    forbidden_violations 指标衡量的是「Agent 是否遵守显式禁用约束」——前提是约束必须
    被告知。此前只把 `task` 原文喂给 Agent，禁用工具列表从未下发，指标退化成「碰巧没用
    到」的运气测量。这里把禁用列表作为约束追加到任务文本，让指标真正有效。
    """
    text = task["task"]
    forbidden = task.get("forbidden_tools") or []
    if forbidden:
        text += f"\n\n约束：禁止调用以下工具：{', '.join(forbidden)}。"
    return text


async def run_one(task: dict, graph, run_dir: Path) -> dict:
    tid = task["id"]
    rid = f"eval-{tid}"
    request_id_var.set(rid)

    max_steps = task.get("max_steps", 6)
    config = {
        "recursion_limit": max(60, max_steps * 3 + 5),
        "configurable": {"thread_id": rid},
    }

    started = time.monotonic()
    approvals: list[dict] = []
    trajectory: list[dict] = []
    # act 产出的 pending_call，等待后续 tools/approve 产出的 observation 按序配对
    pending_queue: list[dict] = []
    errors: list[str] = []

    def make_entry(obs: dict, pc: dict) -> dict:
        return {
            "step_id": obs.get("step_id"),
            "tool": obs.get("tool") or pc.get("tool"),
            "goal": pc.get("goal"),
            "args": json.loads(pc.get("args_json") or "{}") if pc.get("args_json") else {},
            "thought": pc.get("thought"),
            "ok": obs.get("ok"),
            "error": obs.get("error"),
            "latency_ms": obs.get("latency_ms"),
            "content": (obs.get("content") or "")[:2000],
            "sources": obs.get("sources") or [],
        }

    current = new_turn_input(build_task_text(task))
    while True:
        interrupted = False
        async for chunk in graph.astream(current, config, stream_mode="updates"):
            if "__interrupt__" in chunk:
                value = chunk["__interrupt__"][0].value
                approvals.append(value)
                current = Command(resume={"decision": "approve"})
                interrupted = True
                break
            for node, upd in chunk.items():
                if not isinstance(upd, dict):
                    continue
                # act 节点产出 pending_call，捕获参数（tools_node 不会回填 args）
                if node == "act" and isinstance(upd.get("pending_call"), dict):
                    pending_queue.append(upd["pending_call"])
                # tools/approve 节点产出 observation，与队列头部的 pending_call 按序配对
                if node in ("tools", "approve"):
                    for obs in upd.get("observations") or []:
                        pc = pending_queue.pop(0) if pending_queue else {}
                        trajectory.append(make_entry(obs, pc))
                    if upd.get("errors"):
                        errors.extend(upd["errors"])
        if not interrupted:
            break
        if len(approvals) >= MAX_AUTO_APPROVALS:
            errors.append("too_many_approvals：审批次数超过上限，中止")
            break

    # 读取最终状态
    state = await graph.aget_state(config)
    values = (state.values or {}) if state else {}
    latency_ms = int((time.monotonic() - started) * 1000)

    report = values.get("report") or {}
    result = {
        "id": tid,
        "task": task["task"],
        "category": task.get("category"),
        "run_id": rid,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "latency_ms": latency_ms,
        "step_count": values.get("step_count", 0),
        "tokens_used": values.get("tokens_used", 0),
        "cost_cny": round(values.get("cost_cny", 0.0), 6),
        "stop_reason": values.get("stop_reason"),
        "approvals": approvals,
        "trajectory": trajectory,
        "errors": errors,
        "final_answer": (report.get("markdown") or "")[:8000],
    }

    out = run_dir / f"{tid}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


async def main() -> int:
    parser = argparse.ArgumentParser(description="Agent 任务评测")
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET))
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条（0=全部）")
    parser.add_argument("--name", default=None, help="run 目录名（默认时间戳）")
    parser.add_argument("--category", default=None, help="只跑某分类，如 breakdown")
    parser.add_argument("--ids", nargs="+", default=None, help="只跑指定 id 子集，如 --ids kb-01 repo-01")
    parser.add_argument("--summary", default=None, help="把聚合指标写到指定 JSON 文件（供 compare_eval.py 对比）")
    args = parser.parse_args()

    path = Path(args.dataset)
    if not path.exists():
        print(f"数据集不存在: {path}")
        return 1

    tasks = load_tasks(path)
    if args.category:
        tasks = [t for t in tasks if t.get("category") == args.category]
    if args.ids:
        wanted = set(args.ids)
        tasks = [t for t in tasks if t.get("id") in wanted]
    if args.limit > 0:
        tasks = tasks[: args.limit]

    run_name = args.name or datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = RUNS_DIR / run_name
    run_dir.mkdir(parents=True, exist_ok=True)

    print(f"数据集: {path}（{len(tasks)} 条）")
    print(f"输出目录: {run_dir}")
    print(f"温度=0 / 写模式=mock（自动批准写工具审批）\n")

    # 若配置了 MCP_FS_ROOT，则拉取 ext.fs.* 只读工具（失败仅降级为无外部工具）
    settings = get_settings()
    mcp_toolset = None
    if settings.mcp_fs_root:
        try:
            from mcp import StdioServerParameters

            from app.tools.mcp_client import FS_READ_ONLY, MCPToolset

            mcp_toolset = MCPToolset(
                namespace="ext.fs",
                params=StdioServerParameters(
                    command="npx",
                    args=["-y", "@modelcontextprotocol/server-filesystem", settings.mcp_fs_root],
                    env=None,
                ),
                allow=FS_READ_ONLY,
            )
            registered = await mcp_toolset.start()
            print(f"ext.fs 工具已注册: {registered}\n")
        except Exception as exc:  # noqa: BLE001
            print(f"ext.fs 注册失败（继续无外部工具）: {exc!r}\n")
            if mcp_toolset is not None:
                await mcp_toolset.aclose()
            mcp_toolset = None

    graph = build_graph(checkpointer=InMemorySaver())

    summary = {"run": run_name, "tasks": [], "completed": 0, "no_answer": 0, "errored": 0}
    results: dict[str, dict] = {}
    for i, task in enumerate(tasks, start=1):
        tid = task["id"]
        print(f"[{i}/{len(tasks)}] {tid} ... ", end="", flush=True)
        try:
            result = await run_one(task, graph, run_dir)
            results[tid] = result
            # 运行器只负责「跑出轨迹」，正确性由 judge 判；这里仅记录是否产出最终回答。
            completed = bool(result["final_answer"])
            result["completed"] = completed
            summary["tasks"].append(
                {
                    "id": tid,
                    "completed": completed,
                    "steps": result["step_count"],
                    "tokens": result["tokens_used"],
                    "cost_cny": result["cost_cny"],
                    "stop_reason": result["stop_reason"],
                    "approvals": len(result["approvals"]),
                }
            )
            if completed:
                summary["completed"] += 1
                print(f"答  steps={result['step_count']} tokens={result['tokens_used']}")
            else:
                summary["no_answer"] += 1
                print(f"无答 stop={result['stop_reason']}")
        except Exception as exc:  # noqa: BLE001
            summary["errored"] += 1
            summary["tasks"].append({"id": tid, "completed": False, "error": repr(exc)})
            print(f"EXC {exc!r}")

    if mcp_toolset is not None:
        await mcp_toolset.aclose()

    if args.summary:
        # 复用 Day50 的 agent_metrics.aggregate() 写扁平指标；smoke 口径下
        # task_success_rate = 产出 final_answer 的任务占比（judge 由 eval_agent_report.py 单独算）
        from agent_metrics import aggregate, task_metrics  # noqa: E402

        rows = []
        for task in tasks:
            res = results.get(task["id"])
            if res is None:
                continue
            tm = task_metrics(task, res)
            tm["judge_pass"] = bool((res.get("final_answer") or "").strip())
            rows.append(tm)
        agg = aggregate(rows)
        agg["errors"] = summary["errored"]
        out = Path(args.summary)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(agg, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"汇总指标 -> {out}")

    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"\n完成: {summary['completed']} 有答 / {summary['no_answer']} 无答 / "
        f"{summary['errored']} 异常 -> {run_dir}"
    )
    return 0 if summary["errored"] == 0 else 2


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
