"""Tool Registry 单测：schema / 正常执行 / 非法参数 / 未知工具 / 超时。"""

import asyncio

import pytest

import app.tools.builtin  # noqa: F401  导入即注册 calculator
import app.tools.registry as R


@pytest.mark.asyncio
async def test_openai_schema():
    tools = R.to_openai_tools(["calculator"])
    assert len(tools) == 1
    fn = tools[0]
    assert fn["type"] == "function"
    assert fn["function"]["name"] == "calculator"
    assert fn["function"]["parameters"]["required"] == ["expression"]


@pytest.mark.asyncio
async def test_ok():
    r = await R.execute("calculator", '{"expression":"(3+5)*2"}')
    assert r.ok is True
    assert r.content == "16"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "raw",
    [
        '{"expr":"1+1"}',                          # 缺 expression 字段
        "not json",                                # 非法 JSON
        '{"expression":"__import__(\'os\')"}',     # 代码注入 → ast 拒绝
        '{"expression":"2**99999"}',               # 超大指数 → ast 拒绝
    ],
)
async def test_bad_args_return_error(raw):
    r = await R.execute("calculator", raw)
    assert r.ok is False
    assert r.error


@pytest.mark.asyncio
async def test_unknown_tool():
    r = await R.execute("no_such_tool", "{}")
    assert r.ok is False
    assert r.error.startswith("unknown_tool")


@pytest.mark.asyncio
async def test_timeout():
    @R.register(name="_slow", timeout_s=0.05)
    async def _slow(args):
        await asyncio.sleep(1)

    try:
        r = await R.execute("_slow", "{}")
        assert r.ok is False
        assert "timeout" in r.error
    finally:
        R._REGISTRY.pop("_slow", None)
