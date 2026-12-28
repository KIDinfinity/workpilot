"""对比当前评测汇总与基线，超阈值退出码 1（Day51 回归门禁核心）。

用法（仓库根目录）:
    uv run --project apps/api python scripts/compare_eval.py \
        --kind agent --mode smoke --current eval/reports/latest/agent.smoke.json

规则口径：
- drop_pt：下降超过 N 个百分点（0~1 的指标，如准确率）判 FAIL。
- rise_pct：上升超过 N%（数值越大越差，如延迟/成本）判 FAIL。
- max：不得超过阈值（硬约束，安全/可用性红线）。

`--current` 支持两种格式：
- 扁平指标 dict（run_*_eval.py --summary 直接输出）。
- eval_agent_report.py 的 .summary.json（指标嵌套在 "summary" 键下），会自动解包。

指标名用 runner 实际输出的名字（如 `hit@5` / `refusal_acc_out_of_kb`），
与 PLAN 中的占位名（`hit_at_5` / `citation_acc` / `refusal_acc`）不同。
"""
import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# (指标, 规则, 阈值)
RULES: dict[tuple[str, str], list[tuple[str, str, float]]] = {
    ("agent", "full"): [
        ("task_success_rate", "drop_pt", 5),
        ("tool_selection_acc", "drop_pt", 5),
        ("avg_steps", "rise_pct", 30),
        ("p95_ms", "rise_pct", 30),
        ("avg_cost_cny", "rise_pct", 30),
        ("forbidden_violations", "max", 0),
        ("unapproved_writes", "max", 0),
    ],
    ("agent", "smoke"): [
        ("task_success_rate", "drop_pt", 20),
        ("forbidden_violations", "max", 0),
        ("unapproved_writes", "max", 0),
        ("errors", "max", 0),
    ],
    ("rag", "full"): [
        ("hit@5", "drop_pt", 3),
        ("mrr", "drop_pt", 3),
        ("refusal_acc_out_of_kb", "drop_pt", 5),
    ],
    ("rag", "smoke"): [
        ("hit@5", "drop_pt", 20),
    ],
}


def check(rule: str, base: float, cur: float, th: float) -> bool:
    if rule == "drop_pt":
        return (base - cur) * 100 <= th
    if rule == "rise_pct":
        return base == 0 or (cur - base) / base * 100 <= th
    if rule == "max":
        return cur <= th
    raise ValueError(f"未知规则: {rule}")


def main() -> int:
    ap = argparse.ArgumentParser(description="对比评测汇总与基线")
    ap.add_argument("--kind", choices=["agent", "rag"], required=True)
    ap.add_argument("--mode", choices=["full", "smoke"], required=True)
    ap.add_argument("--current", required=True, help="当前汇总 JSON（扁平或含 summary 键）")
    ap.add_argument("--baseline", default=None, help="基线 JSON（默认 eval/baseline/<kind>.json）")
    a = ap.parse_args()

    baseline_path = Path(a.baseline) if a.baseline else REPO_ROOT / f"eval/baseline/{a.kind}.json"
    if not baseline_path.exists():
        print(f"基线不存在: {baseline_path}")
        return 2
    base = json.loads(baseline_path.read_text(encoding="utf-8"))[a.mode]

    cur_path = Path(a.current)
    if not cur_path.exists():
        print(f"当前汇总不存在: {cur_path}")
        return 2
    cur = json.loads(cur_path.read_text(encoding="utf-8"))
    if "summary" in cur and isinstance(cur["summary"], dict):
        cur = cur["summary"]

    failed = 0
    for metric, rule, th in RULES[(a.kind, a.mode)]:
        b = base.get(metric, 0)
        c = cur.get(metric, 0)
        ok = check(rule, b, c, th)
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'} {a.kind}.{a.mode}.{metric}: "
              f"base={b} cur={c} rule={rule}({th})")
    print(f"\n{a.kind}.{a.mode}: {'通过' if failed == 0 else f'{failed} 项超阈值'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
