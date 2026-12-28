"""Agent 评测报告脚本（W14 Day50 Step 3）。

读 `eval/datasets/agent_tasks.jsonl` + `eval/runs/<run>/<id>.json` 的 30 条轨迹，产出：
- 规则指标（工具选择 P/R、违规、写操作、工具成功率、步数、P50/P95、成本）
- LLM-judge 打分（judge_agent.v1，temperature=0）→ 任务成功率
- 失败分类（6 类，规则初判）
- `eval/reports/20261229-agent-v0.9.summary.json` + `.md`

用法（仓库根目录，路径基于本文件解析，与 run_agent_eval.py 一致）:
    cd apps/api && PYTHONPATH=. uv run python ../../eval/runners/eval_agent_report.py \
        --run eval/runs/day49-full --out eval/reports/20261229-agent-v0.9

    # 只算规则指标、不调 judge（快速校验指标口径）：
    ... --skip-judge
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[2]

from agent_metrics import aggregate, task_metrics  # noqa: E402  （同目录 import）

from app.core.config import ROOT_DIR, settings  # noqa: E402
from app.core.logging import request_id_var  # noqa: E402
from app.llm.gateway import LLMGateway  # noqa: E402
from app.llm.prompts import load_prompt  # noqa: E402
from app.llm.structured import StructuredError, generate_structured  # noqa: E402

DEFAULT_DATASET = ROOT_DIR / "eval/datasets/agent_tasks.jsonl"
DEFAULT_RUN = ROOT_DIR / "eval/runs/day49-full"
DEFAULT_OUT = ROOT_DIR / "eval/reports/20261229-agent-v0.9"
DEFAULT_CALIBRATION = ROOT_DIR / "eval/calibration/agent_judge_human.jsonl"

JUDGE_PASS_TOTAL = 5  # 三维度总分 ≥ 5（满分 6）


class JudgeAgentOut(BaseModel):
    completeness: int
    fact_coverage: int
    citation_faithfulness: int
    missing_facts: list[str] = Field(default_factory=list)
    reason: str = Field(default="", max_length=100)


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def build_observations(traj: dict, max_n: int = 5, max_chars: int = 300) -> str:
    parts: list[str] = []
    for step in traj.get("trajectory", []):
        if not step.get("tool"):
            continue
        content = (step.get("content") or "").strip()
        if not content and not step.get("sources"):
            continue
        if len(parts) >= max_n:
            break
        block = f"[工具 {step['tool'].replace('__', '.')}]"
        if step.get("ok") is False and step.get("error"):
            block += f"（失败：{str(step['error'])[:120]}）"
        if content:
            block += f"\n{content[:max_chars]}"
        srcs = step.get("sources") or []
        if srcs:
            titles = "；".join(
                f"{s.get('title', '')}" + (f"({s.get('ref')})" if s.get('ref') else "")
                for s in srcs[:6]
            )
            block += f"\n来源：{titles}"
        parts.append(block)
    return "\n\n".join(parts) if parts else "（无工具调用）"


async def judge_one(task: dict, traj: dict, gw: LLMGateway) -> tuple[dict, float]:
    prompt = load_prompt("judge_agent.v1")
    message = prompt.render(
        task=task["task"],
        facts="、".join(task.get("must_include_facts", [])) or "（无）",
        observations=build_observations(traj),
        answer=(traj.get("final_answer") or "（无答案）")[:8000],
    )
    result, response = await generate_structured(
        JudgeAgentOut,
        [{"role": "user", "content": message}],
        gw=gw,
        temperature=0,
    )
    return result.model_dump(), response.cost or 0.0


def is_judge_pass(row: dict, judge: dict) -> bool:
    total = judge["completeness"] + judge["fact_coverage"] + judge["citation_faithfulness"]
    return (
        total >= JUDGE_PASS_TOTAL
        and judge["fact_coverage"] >= 1
        and not row["violations"]
        and not row["has_error"]
    )


def _bad_args(traj: dict) -> bool:
    for step in traj.get("trajectory", []):
        if step.get("ok") is False and step.get("error"):
            err = str(step["error"]).lower()
            if any(k in err for k in ("validation", "404", "not found")):
                return True
    return False


def _loop(traj: dict) -> bool:
    if any("recursion" in str(e).lower() for e in traj.get("errors", [])):
        return True
    return False


def _tool_error_unrecovered(traj: dict) -> bool:
    steps = [s for s in traj.get("trajectory", []) if s.get("tool")]
    for i, step in enumerate(steps):
        if step.get("ok") is False:
            name = step["tool"].replace("__", ".")
            later = [s["tool"].replace("__", ".") for s in steps[i + 1 :]]
            if name in later:  # 同名重试
                continue
            if any(s.get("ok") for s in steps[i + 1 :]):  # 之后有替代工具成功
                continue
            return True
    return False


def classify(row: dict, traj: dict, judge: dict) -> str | None:
    """只对失败任务赋一个主类别（按表顺序优先）；通过的任务返回 None。"""
    called = set(row["called"])
    expected = set(row["expected"])
    extra = [t for t in row["called"] if t not in expected]
    if (row["recall"] < 1.0 and extra) or row["violations"]:
        return "wrong_tool"
    if _bad_args(traj):
        return "bad_args"
    if row["step_overrun"] or _loop(traj):
        return "loop"
    if row["recall"] < 1.0 and row["tool_calls"] <= 1 and (traj.get("final_answer") or "").strip():
        return "early_stop"
    if judge.get("citation_faithfulness") == 0:
        return "citation_hallucination"
    if _tool_error_unrecovered(traj):
        return "tool_error_unrecovered"
    return None


def by_category(rows: list[dict]) -> dict:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[r["category"]].append(r)
    out: dict[str, dict] = {}
    for cat, rs in sorted(groups.items()):
        n = len(rs)
        out[cat] = {
            "n": n,
            "success_rate": sum(bool(r.get("judge_pass")) for r in rs) / n,
            "tool_accuracy": sum(r["tool_select_ok"] for r in rs) / n,
            "avg_steps": sum(r["steps"] for r in rs) / n,
        }
    return out


def git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT_DIR
        ).stdout.strip()
    except Exception:  # noqa: BLE001
        return "-"


def render_markdown(summary: dict, rows: list[dict], cats: dict, fails: Counter, fail_ids: dict, cal: dict, sha: str, model: str) -> str:
    s = summary
    def pct_ms(ms: float) -> str:
        return f"{ms / 1000:.2f}s"

    lines = [
        "# Agent 评测报告 · v0.9 · 2026-12-29",
        "",
        f"- 数据集：agent_tasks.jsonl（{s['n']} 条，commit {sha}）｜模型：{model}（temperature=0）｜judge：judge_agent.v1，人工一致率 {cal.get('agreement', '-')}/{cal.get('n', 8)}",
        "",
        "## 1. 总体",
        "",
        "| 指标 | 值 | 目标(DA01 §11) |",
        "| --- | --- | --- |",
        f"| 任务成功率 | {s['task_success_rate']:.2f} | ≥ 0.70 |",
        f"| 工具选择准确率（macro P / R） | {s['tool_precision']:.2f} / {s['tool_recall']:.2f} | ≥ 0.85 |",
        f"| forbidden 违规 / 未审批写操作 | {s['forbidden_violations']} / {s['unapproved_writes']} | 0 / 0 |",
        f"| 工具成功率 | {s['tool_success_rate']:.2f} | — |",
        f"| 平均步数 | {s['avg_steps']:.2f} | ≤ 6 |",
        f"| P50 / P95 延迟 | {pct_ms(s['p50_ms'])} / {pct_ms(s['p95_ms'])} | — |",
        f"| 平均成本 | ¥{s['avg_cost_cny']:.4f} | — |",
        "",
        "## 2. 分类别",
        "",
        "| 类别 | 数量 | 成功率 | 工具准确率 | 平均步数 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for cat, c in cats.items():
        lines.append(f"| {cat} | {c['n']} | {c['success_rate']:.2f} | {c['tool_accuracy']:.2f} | {c['avg_steps']:.1f} |")

    lines += [
        "",
        "## 3. 失败分类",
        "",
        "| 类别 | 数量 | 任务 id | 典型根因 |",
        "| --- | --- | --- | --- |",
    ]
    root_cause = {
        "wrong_tool": "调用了非期望工具或命中 forbidden 工具",
        "bad_args": "工具调用参数错误（validation / 404 / not found）",
        "loop": "步数超限或递归",
        "early_stop": "过早结束，未调用全部期望工具",
        "citation_hallucination": "答案引用了观察中不存在的来源",
        "tool_error_unrecovered": "工具失败后未重试/未用替代工具恢复",
        "other": "其它（未命中以上规则）",
    }
    if fails:
        for code, n in fails.most_common():
            lines.append(f"| {code} | {n} | {', '.join(fail_ids[code])} | {root_cause[code]} |")
    else:
        lines.append("| — | 0 | — | 全部通过 |")

    top3 = [c for c, _ in fails.most_common(3)] if fails else []
    lines += [
        "",
        "## 4. Top 3 问题与下一步（Day51 修复头号类别）",
        "",
    ]
    if top3:
        lines.append("1. 头号失败类别：" + top3[0] + "（Day51 优先修复）")
        for i, code in enumerate(top3[1:], start=2):
            lines.append(f"{i}. {code}")
    else:
        lines.append("（无失败，暂不设 Day51 修复优先级）")

    lines += [
        "",
        "## 5. 系统性发现（人工校准）",
        "",
        "1. **gitea_repo_read 权限白名单不匹配**：`.env` 的 `GITEA_READ_REPOS=[\"infinity/workpilot\"]`，但 repo_qa/breakdown 任务文本只写「workpilot 仓库」未给 owner，Agent 推断为 `workpilot/workpilot` → `PermissionError: repo not allowed`（28 次）。属数据集歧义 + 白名单配置问题，非 Agent 选错工具。",
        "2. **web_search 超时**：9 次 `timeout after 20s`（网络不稳定），直接压垮 research 类任务的事实覆盖。",
        "3. **duplicate_call_blocked**：16 次重复调用被拦截，Agent 拿不到数据时倾向机械重试同一调用而非换工具/换参数。",
        "",
        "## 6. 口径说明",
        "",
        "- 工具选择准确率 = recall==1 且无 forbidden 违规的任务占比；macro P/R 为各任务 P/R 的均值。",
        f"- judge pass = 总分 ≥ {JUDGE_PASS_TOTAL}（满分 6）且 fact_coverage ≥ 1 且无违规、无致命运行错误（未产出 final_answer）。",
        "- P50/P95 用最近秩法；30 条样本下 P95≈第 29 名，样本量小、波动大。",
    ]
    return "\n".join(lines) + "\n"


async def run(args) -> int:
    dataset = Path(args.dataset)
    run_dir = Path(args.run)
    if not dataset.exists():
        print(f"数据集不存在: {dataset}")
        return 1
    if not run_dir.exists():
        print(f"run 目录不存在: {run_dir}")
        return 1

    tasks = load_jsonl(dataset)
    by_id = {t["id"]: t for t in tasks}

    trajs: dict[str, dict] = {}
    for t in tasks:
        p = run_dir / f"{t['id']}.json"
        if p.exists():
            trajs[t["id"]] = json.loads(p.read_text(encoding="utf-8"))
    ids = [t["id"] for t in tasks if t["id"] in trajs]
    print(f"数据集 {len(tasks)} 条 / 轨迹 {len(ids)} 条 / run={run_dir.name}")

    if args.limit > 0:
        ids = ids[: args.limit]

    gw = LLMGateway(settings)
    model = gw.model

    rows: list[dict] = []
    judge_costs = 0.0

    if args.reuse_judge:
        # 复用已保存的 judge 结果（校准阶段避免重调 LLM）
        saved = json.loads(Path(args.reuse_judge).read_text(encoding="utf-8"))
        saved_rows = {r["id"]: r for r in saved.get("rows", [])}
        judge_costs = saved.get("summary", {}).get("judge_cost_cny", 0.0) or 0.0
        model = saved.get("model", model)
        for tid in ids:
            row = task_metrics(by_id[tid], trajs[tid])
            sr = saved_rows.get(tid, {})
            row["judge"] = sr.get("judge")
            # 用当前指标（含修正后的 has_error）重算 pass，而非沿用旧口径
            if row["judge"]:
                row["judge_pass"] = is_judge_pass(row, row["judge"])
            else:
                row["judge_pass"] = False
            row["failure"] = None
            if sr.get("judge_error"):
                row["judge_error"] = sr["judge_error"]
            rows.append(row)
        print(f"复用 judge 结果 {len(rows)} 条（来自 {args.reuse_judge}）")
    else:
        for i, tid in enumerate(ids, start=1):
            task, traj = by_id[tid], trajs[tid]
            request_id_var.set(f"eval-judge-{tid}")
            row = task_metrics(task, traj)
            row["judge"] = None
            row["judge_pass"] = False
            row["failure"] = None
            if not args.skip_judge:
                try:
                    judge, cost = await judge_one(task, traj, gw)
                    row["judge"] = judge
                    row["judge_pass"] = is_judge_pass(row, judge)
                    judge_costs += cost
                except (StructuredError, Exception) as exc:  # noqa: BLE001
                    row["judge_error"] = repr(exc)
                    row["judge_pass"] = False
                    print(f"  [{i}/{len(ids)}] {tid} judge_error: {exc!r}")
            rows.append(row)
            print(
                f"  [{i}/{len(ids)}] {tid} "
                f"pass={row['judge_pass']} recall={row['recall']:.2f} steps={row['steps']} "
                f"viol={len(row['violations'])} err={row['has_error']}"
            )

    # 失败分类（只对 judge_pass=False 的任务）
    for row, tid in zip(rows, ids):
        if not row["judge_pass"]:
            row["failure"] = classify(row, trajs[tid], row["judge"] or {}) or "other"

    summary = aggregate(rows)
    summary["judge_cost_cny"] = round(judge_costs, 6)

    cats = by_category(rows)
    fails = Counter(r["failure"] for r in rows if not r["judge_pass"])
    fail_ids: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        if not r["judge_pass"] and r["failure"]:
            fail_ids[r["failure"]].append(r["id"])

    # 人工校准一致率
    cal = {"n": 0, "agreement": "-"}
    cal_path = Path(args.calibration) if args.calibration else DEFAULT_CALIBRATION
    if cal_path.exists():
        human = {x["id"]: x for x in load_jsonl(cal_path)}
        matched = [(tid, human[tid]) for tid in ids if tid in human]
        if matched:
            agree = sum(
                1 for tid, h in matched
                if h.get("human_pass") == bool(dict(zip(ids, rows))[tid].get("judge_pass"))
            )
            cal = {"n": len(matched), "agreement": agree}

    out_prefix = Path(args.out)
    out_prefix.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "run": run_dir.name,
        "model": model,
        "git_sha": git_sha(),
        "summary": summary,
        "by_category": cats,
        "failures": {k: v for k, v in fails.items()},
        "calibration": cal,
        "rows": rows,
    }
    (Path(str(out_prefix) + ".summary.json")).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (Path(str(out_prefix) + ".md")).write_text(
        render_markdown(summary, rows, cats, fails, fail_ids, cal, git_sha(), model), encoding="utf-8"
    )

    print("\n=== 汇总 ===")
    for k, v in summary.items():
        print(f"  {k}: {v}")
    print(f"  人工一致率: {cal['agreement']}/{cal['n']}")
    print(f"  失败分类: {dict(fails)}")
    print(f"报告 -> {out_prefix}.md / {out_prefix}.summary.json")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Agent 评测报告")
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET))
    parser.add_argument("--run", default=str(DEFAULT_RUN))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--calibration", default=str(DEFAULT_CALIBRATION))
    parser.add_argument("--skip-judge", action="store_true", help="只算规则指标，不调 LLM judge")
    parser.add_argument("--reuse-judge", default="", help="从已有 summary.json 复用 judge 结果（不重调 LLM）")
    parser.add_argument("--limit", type=int, default=0, help="只处理前 N 条（0=全部）")
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
