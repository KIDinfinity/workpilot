"""Day36 Step2：多工具循环 CLI Demo。

用法（从仓库根，PYTHONPATH 指向 apps/api 才能 import app.*）：

    cd ~/lab/workpilot && PYTHONPATH=apps/api uv run --project apps/api python scripts/tool_demo.py "问题"
"""

import asyncio
import sys

from app.agent.tool_loop import run_tool_loop


async def main(q: str) -> None:
    r = await run_tool_loop(q)
    for s in r.steps:
        print(f"[step {s.step}] {s.tool}({s.args}) ok={s.ok} {s.latency_ms}ms {s.error or ''}")
    print(f"\n=== answer (tokens={r.total_tokens}, max_steps_hit={r.hit_max_steps}) ===\n{r.answer}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: tool_demo.py <问题>")
        sys.exit(1)
    asyncio.run(main(sys.argv[1]))
