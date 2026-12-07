"""Day40 Step4 / Day41 Step4：LangGraph 状态图循环 CLI，打印完整 trace（与 agent_v0.py 同格式）。

用法（从 apps/api 运行，PYTHONPATH 指向 apps/api 才能 import app.*）：

    cd ~/lab/workpilot/apps/api && uv run python ../../scripts/agent_v1.py --task "任务"

断点续跑（Day41）：先跑一次拿到 run_id，再用同一 run_id 续跑：

    cd ~/lab/workpilot/apps/api && uv run python ../../scripts/agent_v1.py --resume <run_id>
"""

import argparse
import asyncio
import json
import uuid

from app.agent.runner import run_v1_events
from app.core.config import get_settings


async def run_task(task: str, run_id: str) -> None:
    async for e in run_v1_events(task, run_id=run_id):
        print(f"{e.seq:>2} {e.type:<11} {json.dumps(e.data, ensure_ascii=False)[:160]}")


async def run_resume(run_id: str) -> None:
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    from app.agent.graph import build_graph

    async with AsyncSqliteSaver.from_conn_string(get_settings().checkpoint_db) as saver:
        graph = build_graph(checkpointer=saver)
        config = {"recursion_limit": 60, "configurable": {"thread_id": run_id}}
        snap = await graph.aget_state(config)
        if snap is None or snap.values == {}:
            print(f"未找到 run_id={run_id} 的 checkpoint，请先跑一次 --task")
            return
        print(f"续跑 run_id={run_id}，当前 step={snap.values.get('step_count')}，next={snap.next}")
        # input_state=None 表示「从 checkpoint 续跑」
        async for e in run_v1_events("", run_id=run_id, graph=graph, input_state=None):
            print(f"{e.seq:>2} {e.type:<11} {json.dumps(e.data, ensure_ascii=False)[:160]}")


def main() -> None:
    parser = argparse.ArgumentParser(description="LangGraph v1 Agent CLI（支持断点续跑）")
    parser.add_argument("--task", help="要执行的任务文本")
    parser.add_argument("--resume", help="断点续跑的 run_id（thread_id）")
    args = parser.parse_args()

    if args.resume:
        asyncio.run(run_resume(args.resume))
    elif args.task:
        run_id = uuid.uuid4().hex
        print(f"run_id={run_id}")
        asyncio.run(run_task(args.task, run_id))
    else:
        parser.error("必须提供 --task 或 --resume")


if __name__ == "__main__":
    main()
