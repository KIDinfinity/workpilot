"""Day39：Agent v0 冒烟 runner —— 逐条消费 loop_v0.run_events()，产出基线报告。

用法（从仓库根目录，需已配置 LLM 密钥于 .env）：

    cd ~/lab/workpilot && uv run --project apps/api python eval/runners/run_agent_smoke.py

- 数据集：`eval/datasets/agent_smoke.jsonl`（10 条，W11 Day42 v0/v1 对比复用）。
- 逐条 in-process 消费 `run_events()`，记录 stop_reason / steps / tokens / cost /
  耗时 / 工具序列 / 报告 Markdown。
- 产物：
  - 每任务报告 `eval/reports/agent-v0-smoke/<id>.md`（提交）
  - 汇总表 `eval/reports/<YYYYMMDD>-agent-v0-smoke.md`（提交，含人工判定列）
  - 运行明细 `eval/runs/<YYYYMMDD>-agent-v0-smoke.jsonl`（含完整报告，忽略）
- 只读数据集、只写 report/runs，不改任何产品代码。
"""

import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

from app.agent.loop_v0 import run_events
from app.agent.schemas import AgentEvent

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "eval/datasets/agent_smoke.jsonl"
REPORT_DIR = ROOT / "eval/reports/agent-v0-smoke"
RUNS_DIR = ROOT / "eval/runs"


def load_rows() -> list[dict]:
    text = DATASET.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


async def run_one(task: str) -> dict:
    """消费一次 run_events()，收集事件并汇总。"""
    events: list[AgentEvent] = []
    t0 = time.perf_counter()
    async for e in run_events(task):
        events.append(e)
    elapsed = time.perf_counter() - t0

    done = next((e for e in events if e.type == "done"), None)
    report = next((e for e in events if e.type == "report"), None)
    error = next((e for e in events if e.type == "error"), None)
    tools = [e.data.get("tool") for e in events if e.type == "tool_call"]
    plans = [e for e in events if e.type == "plan"]
    decisions = [e.data.get("action") for e in events if e.type == "decision"]

    d = done.data if done else {}
    return {
        "events": [e.model_dump(mode="json") for e in events],
        "stop_reason": d.get("stop_reason", "error" if error else "unknown"),
        "steps": d.get("steps", 0),
        "tokens": d.get("tokens", 0),
        "cost_cny": d.get("cost_cny", 0.0),
        "latency_s": round(elapsed, 1),
        "tools": tools,
        "n_plans": len(plans),
        "decisions": decisions,
        "replans": plans[-1].data.get("replan", 0) if plans else 0,
        "report_md": (report.data.get("markdown", "") if report else ""),
        "n_sources": len((report.data.get("report", {}) or {}).get("sources", []) if report else []),
        "error": (error.data.get("message") if error else None),
    }


def render_report(row: dict, out: dict) -> str:
    lines = [
        f"# {row['id']} · Agent v0 冒烟",
        "",
        f"**任务**：{row['task']}",
        "",
        f"**期望**：{row['expect']}",
        "",
        "## 运行指标",
        "",
        f"| 项 | 值 |",
        "|---|---|",
        f"| stop_reason | {out['stop_reason']} |",
        f"| steps | {out['steps']} |",
        f"| tokens | {out['tokens']} |",
        f"| cost (¥) | {out['cost_cny']:.4f} |",
        f"| 耗时 (s) | {out['latency_s']} |",
        f"| 工具序列 | {', '.join(out['tools']) or '（无）'} |",
        f"| 规划次数 | {out['n_plans']}（重规划 {out['replans']} 次） |",
        f"| 决策 | {', '.join(out['decisions']) or '（无）'} |",
        f"| 来源数 | {out['n_sources']} |",
        "",
        "## 报告正文",
        "",
        out["report_md"] or "（无报告）",
        "",
        "## 人工判定",
        "",
        "可用：Y / N · 原因：____",
        "",
    ]
    return "\n".join(lines) + "\n"


def render_summary(rows: list[dict], results: list[dict], stamp: str) -> str:
    ok = [r for r in results if r["stop_reason"] not in ("error", "unknown")]
    lines = [
        f"# Agent v0 冒烟 · {stamp}",
        "",
        "| id | stop_reason | steps | tokens | cost(¥) | 耗时s | 工具序列 | 来源 | 人工判定 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for row, r in zip(rows, results):
        tools = ",".join(r["tools"]) or "-"
        lines.append(
            f"| {row['id']} | {r['stop_reason']} | {r['steps']} | {r['tokens']} | "
            f"{r['cost_cny']:.4f} | {r['latency_s']} | {tools} | {r['n_sources']} | "
            f"Y/N: ____ |"
        )
    if ok:
        stats = (
            f"- 成功 {len(ok)}/{len(results)}；平均步数 "
            f"{statistics.mean(r['steps'] for r in ok):.1f}；平均 tokens "
            f"{statistics.mean(r['tokens'] for r in ok):.0f}；平均耗时 "
            f"{statistics.mean(r['latency_s'] for r in ok):.1f}s；总成本 "
            f"¥{sum(r['cost_cny'] for r in ok):.4f}"
        )
    else:
        stats = "- 成功 0/N（全部失败，先检查 LLM 密钥 / 工具可用性）"
    return "\n".join([*lines, "", stats]) + "\n"


async def main() -> None:
    stamp = sys.argv[1] if len(sys.argv) > 1 else time.strftime("%Y%m%d")
    rows = load_rows()
    results = []
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    for row in rows:
        print(f"[run] {row['id']} {row['task'][:40]}...", flush=True)
        out = await run_one(row["task"])
        results.append(out)
        (REPORT_DIR / f"{row['id']}.md").write_text(
            render_report(row, out), encoding="utf-8"
        )
    runs = RUNS_DIR / f"{stamp}-agent-v0-smoke.jsonl"
    runs.write_text(
        "\n".join(
            json.dumps({**row, **{k: v for k, v in r.items() if k != "events"}},
                       ensure_ascii=False)
            for row, r in zip(rows, results)
        )
        + "\n",
        encoding="utf-8",
    )
    summary = ROOT / "eval/reports" / f"{stamp}-agent-v0-smoke.md"
    summary.write_text(render_summary(rows, results, stamp), encoding="utf-8")
    print(render_summary(rows, results, stamp))
    print(f"[summary] {summary}")
    print(f"[runs]    {runs}")


if __name__ == "__main__":
    asyncio.run(main())
