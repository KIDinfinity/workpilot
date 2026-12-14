"""工具注册中心：register / to_openai_tools / execute。

职责：
- register：以装饰器注册工具（重名即报错）。
- to_openai_tools：把注册的工具转成 OpenAI Function Calling 的 tools 列表。
- execute：入参校验 → 执行 → 超时控制 → 错误归一化，永不抛异常，统一返回 ToolResult。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

Permission = Literal["read", "write", "dangerous"]
MAX_CONTENT_CHARS = 6000


@dataclass
class SourceRef:
    """工具产出的引用来源（Day35 起 kb/web/gitea 填，W10 报告做 [S1] 映射）。"""

    kind: Literal["kb", "web", "gitea"]
    ref: str
    title: str = ""


@dataclass
class ToolOutput:
    """工具成功输出：文本 + 可选引用。"""

    text: str
    sources: list[SourceRef] = field(default_factory=list)


@dataclass
class ToolResult:
    """execute 的统一返回：ok=False 时 error 必填，是 Agent 可读的「观察」。"""

    ok: bool
    content: str = ""
    error: str | None = None
    latency_ms: int = 0
    truncated: bool = False
    sources: list[SourceRef] = field(default_factory=list)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    permission: Permission
    func: Callable
    timeout_s: float = 10.0


class _EmptyArgs(BaseModel):
    """无参数工具的默认入参模型。"""


_REGISTRY: dict[str, Tool] = {}


def register(
    *,
    name: str,
    description: str = "",
    args_model: type[BaseModel] = _EmptyArgs,
    permission: Permission = "read",
    timeout_s: float = 10.0,
):
    def deco(func: Callable) -> Callable:
        if name in _REGISTRY:
            raise ValueError(f"duplicate tool: {name}")
        _REGISTRY[name] = Tool(
            name=name,
            description=description,
            args_model=args_model,
            permission=permission,
            func=func,
            timeout_s=timeout_s,
        )
        return func

    return deco


def get_tool(name: str) -> Tool | None:
    return _REGISTRY.get(name)


def to_openai_tools(
    names: list[str] | None = None, allow: tuple[Permission, ...] = ("read",)
) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.args_model.model_json_schema(),
            },
        }
        for t in _REGISTRY.values()
        if t.permission in allow and (names is None or t.name in names)
    ]


async def execute(name: str, raw_args: str | None, *, approved: bool = False) -> ToolResult:
    start = time.perf_counter()

    def done(**kw: Any) -> ToolResult:
        return ToolResult(latency_ms=int((time.perf_counter() - start) * 1000), **kw)

    tool = _REGISTRY.get(name)
    if tool is None:
        return done(ok=False, error=f"unknown_tool: {name}")
    # 纵深防御第二道闸：即使图结构写错 / 新增调用路径，写工具未审批仍被拦截
    if tool.permission != "read" and not approved:
        return done(ok=False, error="approval_required")
    try:
        args = tool.args_model.model_validate_json(raw_args or "{}")
    except ValidationError as e:
        # 校验错误回给模型，模型能据此自我修正参数
        return done(ok=False, error=f"invalid_args: {e.errors(include_url=False)}")
    try:
        out = await asyncio.wait_for(tool.func(args), timeout=tool.timeout_s)
    except TimeoutError:
        return done(ok=False, error=f"timeout after {tool.timeout_s}s")
    except Exception as e:  # 错误归一化：交给 Agent 当作观察，不中断循环
        return done(ok=False, error=f"{type(e).__name__}: {e}")
    out = out if isinstance(out, ToolOutput) else ToolOutput(text=str(out))
    text = out.text
    return done(
        ok=True,
        content=text[:MAX_CONTENT_CHARS],
        truncated=len(text) > MAX_CONTENT_CHARS,
        sources=out.sources,
    )
