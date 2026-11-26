"""Day36 Step4：工具选择评测 runner。

对 eval/datasets/tool_selection.jsonl 的每条用例跑一次 tool_loop（max_steps=3），
用「expected_tools ⊆ 实际调用 且 forbidden_tools ∩ 实际调用 = ∅」判定对错，
结果写入 eval/reports/{date}-tool-selection.md。

用法（从仓库根）：

    cd ~/lab/workpilot && PYTHONPATH=apps/api uv run --project apps/api python eval/runners/run_tool_selection.py
"""

import asyncio
import datetime
import json
from pathlib import Path

from app.agent.tool_loop import run_tool_loop
from app.core.config import ROOT_DIR

DATA = Path(ROOT_DIR) / "eval" / "datasets" / "tool_selection.jsonl"
REPORTS = Path(ROOT_DIR) / "eval" / "reports"


def judge(case: dict, called: set[str]) -> tuple[bool, str]:
    missing = set(case["expected_tools"]) - called
    bad = set(case["forbidden_tools"]) & called
    if not case["expected_tools"] and called:
        return False, "不该调用却调用了 " + ", ".join(sorted(called))
    return (not missing and not bad), (
        "missing=" + ", ".join(sorted(missing)) + " forbidden_hit=" + ", ".join(sorted(bad))
    )


async def main() -> None:
    cases = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows: list[str] = []
    correct = 0
    tokens = 0
    for c in cases:
        r = await run_tool_loop(c["input"], max_steps=3)
        ok, why = judge(c, set(r.tools_called))
        correct += int(ok)
        tokens += r.total_tokens
        called = ", ".join(r.tools_called) or "-"
        rows.append(f"| {c['id']} | {'✓' if ok else '✗'} | {called} | {why if not ok else ''} |")
    acc = correct / len(cases)
    today = datetime.date.today().strftime("%Y%m%d")
    out = REPORTS / f"{today}-tool-selection.md"
    out.write_text(
        "\n".join(
            [
                f"# 工具选择评测 · {datetime.date.today()}",
                f"- 用例数：{len(cases)}  准确率：**{acc:.2%}**  总 tokens：{tokens}",
                "",
                "| id | 结果 | 实际调用 | 错因 |",
                "|---|---|---|---|",
                *rows,
            ]
        ),
        encoding="utf-8",
    )
    print(f"accuracy={acc:.2%} -> {out}")


if __name__ == "__main__":
    asyncio.run(main())
