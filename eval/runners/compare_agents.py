"""Day42：Agent v0（手写）vs v1（LangGraph）量化对比 runner。

逐条消费 `loop_v0.run_events()` 与 `runner.run_v1_events()`，记录成功（judge + 人工）、
步数、延迟、tokens、成本、stop_reason、失败类型，并用 `judge_one`（LLM-as-a-judge）打分。

用法（从仓库根目录，需已配置 LLM 密钥于 .env）：

    cd ~/lab/workpilot/apps/api && PYTHONPATH=. uv run python ../../eval/runners/compare_agents.py

- 数据集：`eval/datasets/agent_smoke.jsonl`（10 条）。
- 控制变量：两版共用同一数据集、模型、提示词、工具与 steps.py 业务函数，差异只在运行时。
- 产物（均在仓库根 `eval/reports/agent-v0-vs-v1/`）：
  - 每任务 × 每版本报告 `<id>-<version>.md`
  - 汇总明细 `raw.json`（含完整 judge 结果）
- 只读数据集，只写 reports，不改产品代码。
"""

import asyncio
import json
import pathlib
import time
import uuid

from judge import judge_one

from app.agent import loop_v0, runner
from app.core.config import ROOT_DIR, settings
from app.llm.gateway import LLMGateway

DATA = ROOT_DIR / "eval/datasets/agent_smoke.jsonl"
OUT = ROOT_DIR / "eval/reports/agent-v0-vs-v1"

# 成功判定：stop_reason 正常（finish / plan_completed）且 judge 判定「报告回答了任务」。
# judge 的 correctness（0/1/2）≥ 1 即「部分正确或以上」；faithfulness/citation 因 agent
# 任务无单一检索上下文，作为次要信号记录、不进入 pass 判定（见报告「已知差异」）。
NORMAL_STOPS = {"finish", "plan_completed"}


async def run_one(version: str, task: str) -> dict:
    """消费一次 run_events / run_v1_events，汇总事件与指标。"""
    gen = loop_v0.run_events if version == "v0" else runner.run_v1_events
    kwargs = {"task": task, "run_id": uuid.uuid4().hex}
    t0, tools, report_md, done, err = time.perf_counter(), [], "", {}, None
    try:
        async for e in gen(**kwargs):
            if e.type == "tool_call":
                tools.append(e.data["tool"])
            if e.type == "report":
                report_md = e.data.get("markdown", "")
            if e.type == "done":
                done = e.data
    except Exception as ex:  # noqa: BLE001 —— 记录失败类型，不中断整批
        err = type(ex).__name__
    return {
        "version": version,
        "latency_s": round(time.perf_counter() - t0, 1),
        "tools": tools,
        "steps": done.get("steps"),
        "tokens": done.get("tokens"),
        "cost_cny": done.get("cost_cny"),
        "stop_reason": done.get("stop_reason"),
        "error": err,
        "report_md": report_md,
    }


def classify(r: dict, judged: dict) -> str:
    if r["error"]:
        return f"exception:{r['error']}"
    if r["stop_reason"] not in NORMAL_STOPS and r["stop_reason"] is not None:
        return r["stop_reason"]
    if not judged["pass"]:
        return "low_quality"
    return "ok"


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    gw = LLMGateway(settings)
    rows = []
    try:
        for line in DATA.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            case = json.loads(line)
            for v in ("v0", "v1"):
                r = await run_one(v, case["task"])
                judged = (
                    (
                        await judge_one(
                            question=case["task"],
                            expected=case.get("expect", ""),
                            context="",
                            answer=r["report_md"],
                            gw=gw,
                        )
                    )[0]
                    if r["report_md"]
                    else None
                )
                j = (
                    {
                        "pass": judged.correctness >= 1,
                        "correctness": judged.correctness,
                        "faithfulness": judged.faithfulness,
                        "citation_correct": judged.citation_correct,
                        "reason": judged.reason,
                    }
                    if judged is not None
                    else {"pass": False, "reason": "no report"}
                )
                r |= {"id": case["id"], "judge": j, "failure": classify(r, j)}
                (OUT / f"{case['id']}-{v}.md").write_text(
                    r["report_md"] or "(no report)", encoding="utf-8"
                )
                rows.append(r)
                print(
                    case["id"], v, r["failure"],
                    "steps=", r["steps"], "tokens=", r["tokens"],
                    "cost=", r["cost_cny"],
                    flush=True,
                )
    finally:
        await gw.aclose()
    (OUT / "raw.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[raw.json] {OUT / 'raw.json'}")


if __name__ == "__main__":
    asyncio.run(main())
