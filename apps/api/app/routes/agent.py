"""Agent Run（SSE）路由（Day38 / Day43）。

`POST /v1/agent/run` 以 SSE 实时推送全部步骤事件，并把运行落 SQLite（AgentRun /
AgentStep）。`GET /v1/agent/runs/{id}` 按 run_id 回放 run + steps。

Day43：`conversation_id` 可选，绑定会话（thread_id = conversation_id）；同一会话有
running / waiting_approval 的运行返回 409；响应头 `X-Conversation-Id` 回传会话 id。

流式响应一旦发出 200 与响应头，异常无法再改 HTTP 状态码，只能发 `error` 事件并
在服务端把 run 置为 failed；详细异常只进日志 / 数据库，不向客户端泄露内部信息。
"""

import logging
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlmodel import col, select

from app.agent import loop_v0, runner
from app.agent.schemas import AgentEvent
from app.core.config import settings
from app.db.models import AgentRun, AgentStep, Conversation, utcnow
from app.db.session import get_session_ctx

router = APIRouter(prefix="/v1/agent", tags=["agent"])
log = logging.getLogger(__name__)


class RunIn(BaseModel):
    task: str = Field(..., min_length=4, max_length=2000)
    conversation_id: str | None = Field(None, max_length=64)


def sse(e: AgentEvent) -> str:
    return f"data: {e.model_dump_json()}\n\n"


async def gen(run_id: str, events):
    """把事件流落库并转成 SSE；模块级函数供 Day45 的 approve 接口复用。"""
    last_seq = 0
    try:
        async for e in events:
            last_seq = e.seq
            with get_session_ctx() as db:
                db.add(
                    AgentStep(
                        run_id=run_id, seq=e.seq, type=e.type, payload=e.model_dump_json()
                    )
                )
                if e.type == "report":
                    run = db.get(AgentRun, run_id)
                    if run is not None:
                        run.report_md = e.data["markdown"]
                if e.type == "done":
                    run = db.get(AgentRun, run_id)
                    if run is not None:
                        run.status = "succeeded"
                        run.stop_reason = e.data["stop_reason"]
                        run.total_tokens = e.data["tokens"]
                        run.cost_cny = e.data["cost_cny"]
                        run.finished_at = utcnow()
                db.commit()
            yield sse(e)
    except Exception as exc:  # 头已发出，只能发 error 事件
        log.exception("agent run failed run_id=%s", run_id)
        with get_session_ctx() as db:
            run = db.get(AgentRun, run_id)
            if run is not None:
                run.status = "failed"
                run.error = str(exc)[:500]
                db.commit()
        yield sse(
            AgentEvent(
                type="error",
                run_id=run_id,
                seq=last_seq + 1,
                data={"message": "agent run failed", "retriable": True},
            )
        )
    finally:
        # 客户端中途断开（未走到 done / error）时，把仍为 running 的 run 置为 failed，
        # 避免会话被永久 409。
        with get_session_ctx() as db:
            run = db.get(AgentRun, run_id)
            if run is not None and run.status == "running":
                run.status = "failed"
                run.error = "client disconnected"
                db.commit()


@router.post("/run")
async def run_agent(body: RunIn, request: Request):
    run_id = uuid.uuid4().hex
    with get_session_ctx() as db:
        cid = body.conversation_id
        if cid:
            if db.get(Conversation, cid) is None:
                raise HTTPException(404, "conversation not found")
            busy = db.exec(
                select(AgentRun).where(
                    AgentRun.conversation_id == cid,
                    AgentRun.status.in_(["running", "waiting_approval"]),
                )
            ).first()
            if busy:
                raise HTTPException(409, "该会话有未完成或待审批的运行")
        else:
            conv = Conversation(title=body.task[:40])
            db.add(conv)
            db.commit()
            cid = conv.id
        db.add(
            AgentRun(
                id=run_id,
                task=body.task,
                conversation_id=cid,
                agent_version=settings.agent_version,
            )
        )
        db.commit()

    events = (
        runner.run_v1_events(
            body.task, run_id=run_id, graph=request.app.state.agent_graph, thread_id=cid
        )
        if settings.agent_version == "v1"
        else loop_v0.run_events(body.task, run_id=run_id)
    )
    return StreamingResponse(
        gen(run_id, events),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "X-Conversation-Id": cid,
        },
    )


@router.get("/runs/{run_id}")
def get_run(run_id: str):
    with get_session_ctx() as db:
        run = db.get(AgentRun, run_id)
        if run is None:
            raise HTTPException(404, "run not found")
        steps = db.exec(
            select(AgentStep).where(AgentStep.run_id == run_id).order_by(col(AgentStep.seq))
        ).all()
        return {"run": run, "steps": steps}
