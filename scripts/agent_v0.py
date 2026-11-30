"""Day37 Step6：plan-act-observe 循环 CLI，打印完整 trace。

用法（从仓库根，PYTHONPATH 指向 apps/api 才能 import app.*）：

    cd ~/lab/workpilot && PYTHONPATH=apps/api uv run --project apps/api python scripts/agent_v0.py "任务"
"""

import asyncio
import json
import sys

from app.agent.loop_v0 import run_events


async def main(task: str) -> None:
    async for e in run_events(task):
        print(f"{e.seq:>2} {e.type:<11} {json.dumps(e.data, ensure_ascii=False)[:160]}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: agent_v0.py <任务>")
        sys.exit(1)
    asyncio.run(main(" ".join(sys.argv[1:])))
