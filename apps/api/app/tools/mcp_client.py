"""MCP Client：把外部 MCP Server（stdio）的只读工具按白名单动态注册为 ``ext.fs.*``。

安全边界（外部 MCP 工具 = 不可信代码 + 不可信输出）：
- 白名单 ``FS_READ_ONLY``：只注册已知只读工具，未知 / 写工具一律不注册（默认拒绝）。
- 命名空间隔离：外部工具名统一加 ``ext.fs.`` 前缀，与内置工具区分。
- 输出按 ``untrusted=True`` 包裹（见 registry.execute），防间接注入。

生命周期：``MCPToolset.start()`` 拉起子进程并完成 ``initialize()``，``aclose()`` 释放；
两者都必须在 FastAPI lifespan 的同一协程里调用（见 main.py）。
"""

from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import Tool

from app.tools import registry

# 只读白名单：官方 filesystem server 的全部只读工具；写工具（write/edit/move/create）不在此列
FS_READ_ONLY = {"read_text_file", "read_file", "read_multiple_files", "list_directory",
                "directory_tree", "search_files", "get_file_info", "list_allowed_directories"}


def select_tools(tools: list[Tool], allow: set[str]) -> list[Tool]:
    """白名单过滤：未知/写工具一律不注册（默认拒绝，不是默认放行）。"""
    return [t for t in tools if t.name in allow]


class MCPToolset:
    def __init__(self, namespace: str, params: StdioServerParameters, allow: set[str]):
        self.namespace, self.params, self.allow = namespace, params, allow
        self._stack = AsyncExitStack()
        self.session: ClientSession | None = None

    async def start(self) -> list[str]:
        """拉起子进程 → initialize → 按白名单把只读工具注册进 registry。

        返回注册成功的内部名列表（``ext.fs.*``）。
        """
        r, w = await self._stack.enter_async_context(stdio_client(self.params))
        self.session = await self._stack.enter_async_context(ClientSession(r, w))
        await self.session.initialize()
        names = []
        for t in select_tools((await self.session.list_tools()).tools, self.allow):
            name = f"{self.namespace}.{t.name}"
            registry.register_external(
                name=name, fn_name=name.replace(".", "__"),  # 函数名不能含 "."
                description=f"[外部MCP:{self.namespace}] {t.description or ''}",
                input_schema=t.inputSchema, permission="read", untrusted=True,
                handler=self._handler(t.name))
            names.append(name)
        return names

    def _handler(self, remote: str):
        async def call(**kwargs) -> str:
            res = await self.session.call_tool(remote, kwargs)
            text = "\n".join(c.text for c in res.content if c.type == "text")
            if res.isError:
                raise RuntimeError(text[:500])
            return text
        return call

    async def aclose(self):
        await self._stack.aclose()
