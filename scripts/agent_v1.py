"""Day40 Step4：LangGraph 状态图循环 CLI，打印完整 trace（与 agent_v0.py 同格式）。

用法（从仓库根，PYTHONPATH 指向 apps/api 才能 import app.*）：

    cd ~/lab/workpilot && PYTHONPATH=apps/api uv run --project apps/api python scripts/agent_v1.py "任务"
"""

import asyncio
import json
import sys
import uuid

from app.agent.runner import run_v1_events


async def main(task: str) -> None:
    run_id = uuid.uuid4().hex
    async for e in run_v1_events(task, run_id=run_id):
        print(f"{e.seq:>2} {e.type:<11} {json.dumps(e.data, ensure_ascii=False)[:160]}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: agent_v1.py <任务>")
        sys.exit(1)
    asyncio.run(main(" ".join(sys.argv[1:])))
