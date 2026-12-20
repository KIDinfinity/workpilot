"""MCP 只读调用入口：POST /v1/tools/invoke（Day46）。

只暴露给 MCP Server 使用的只读工具。双重限制：
- 显式白名单 MCP_EXPOSED（新增工具默认不暴露）；
- permission 必须是 read（纵深防御，任一配置失误也不至于暴露写操作）。

写工具（如 gitea_issue_create）一律 403，保证「未经审批写操作 = 0」。
"""

import json

from fastapi import APIRouter
from pydantic import BaseModel, Field

import app.tools.builtin  # noqa: F401  导入即注册全部内置工具
from app.core.errors import AppError
from app.tools.registry import execute, get_tool

router = APIRouter(prefix="/v1/tools", tags=["tools"])

# 显式白名单：只有这两个 read 工具允许经 MCP 调用
MCP_EXPOSED = {"gitea_repo_read", "gitea_issue_read"}


class InvokeReq(BaseModel):
    name: str
    args: dict = Field(default_factory=dict)


@router.post("/invoke")
async def invoke_tool(req: InvokeReq):
    tool = get_tool(req.name)
    if tool is None:
        raise AppError("TOOL_NOT_FOUND", f"unknown tool: {req.name}", 404)
    if tool.permission != "read" or req.name not in MCP_EXPOSED:
        raise AppError("TOOL_FORBIDDEN", f"tool not exposed to MCP: {req.name}", 403)
    result = await execute(req.name, json.dumps(req.args))  # 复用超时/截断/审计
    return {
        "name": req.name,
        "ok": result.ok,
        "output": result.content,
        "error": result.error,
        "sources": [{"kind": s.kind, "ref": s.ref, "title": s.title} for s in result.sources],
    }
