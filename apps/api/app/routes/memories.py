"""长期记忆查看 / 删除路由（W12 Day44 · M7.3）。

`GET /v1/memories` 列出当前 workspace 的全部记忆；`DELETE /v1/memories/{memory_id}` 删除
单条（memory_id 必须是 UUID，否则 FastAPI 返回 422）。workspace 本周固定 `default`，
W19 加登录后从用户身份获取，不从请求参数直接拼 collection 名。
"""

from uuid import UUID

from fastapi import APIRouter, Request

router = APIRouter(prefix="/v1/memories", tags=["memories"])


@router.get("")
async def list_memories(request: Request):
    return await request.app.state.memory_store.list_all()


@router.delete("/{memory_id}", status_code=204)
async def delete_memory(memory_id: UUID, request: Request):
    await request.app.state.memory_store.delete(str(memory_id))
