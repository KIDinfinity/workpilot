"""SP-B 迷你流程 CLI（W12 Day45）：需求 → 拆解 → 批量审批 → 自动创建 Issue。

用法（从 apps/api 运行，PYTHONPATH 指向 apps/api 才能 import app.*）：

    cd ~/lab/workpilot/apps/api && uv run python ../../scripts/sp_b_pilot.py

流程：读取 data/sample/sp_b_requirement.md → 运行到 interrupt → 终端打印任务草稿 →
`input("全部批准? [y/N]")` → resume → 打印每个 Issue 的创建结果。用独立 thread_id 的
SQLite checkpoint（与 agent 主图同库、不同线程），中断后仍可凭 thread_id 续跑。
"""

import asyncio
import uuid

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from app.core.config import ROOT_DIR, get_settings
from app.llm.gateway import LLMGateway
from app.scenarios.sp_b_req_breakdown.graph import build_spb_graph

REQUIREMENT_PATH = ROOT_DIR / "data" / "sample" / "sp_b_requirement.md"


async def main() -> None:
    requirement = REQUIREMENT_PATH.read_text(encoding="utf-8")
    settings = get_settings()
    gw = LLMGateway(settings)
    thread_id = uuid.uuid4().hex
    config = {"recursion_limit": 60, "configurable": {"thread_id": thread_id}}
    print(f"thread_id={thread_id}（中断后可用它续跑）\n")
    try:
        async with AsyncSqliteSaver.from_conn_string(settings.checkpoint_db) as saver:
            graph = build_spb_graph(checkpointer=saver, gw=gw)

            # 首跑：走到 review 的 interrupt 即暂停
            async for chunk in graph.astream(
                {"requirement": requirement}, config, stream_mode="updates"
            ):
                if "__interrupt__" in chunk:
                    value = chunk["__interrupt__"][0].value
                    drafts = value["drafts"]
                    print(f"共 {len(drafts)} 个任务草稿：\n")
                    for i, d in enumerate(drafts, 1):
                        print(f"{i}. {d['title']}（{d['type']}，{d['estimate_hours']}h）")
                        print(d["body"])
                        print()
                    answer = input("全部批准? [y/N] ").strip().lower()
                    resume = (
                        {"decision": "approve"} if answer == "y" else {"decision": "reject"}
                    )
                    break
            else:
                print("未触发审批中断（可能拆解结果为空）。")
                return

            # 续跑：按决定创建 / 跳过
            async for chunk in graph.astream(
                Command(resume=resume), config, stream_mode="updates"
            ):
                for node, upd in chunk.items():
                    if node == "create" and upd:
                        for r in upd.get("created", []):
                            mark = "✓" if r["ok"] else "✗"
                            print(f"{mark} {r['title']}: {r['text'] or r['error']}")
                    elif node == "review" and upd and not upd.get("decision", {}).get("approved"):
                        print("已拒绝，未创建任何 Issue。")
    finally:
        await gw.aclose()


if __name__ == "__main__":
    asyncio.run(main())
