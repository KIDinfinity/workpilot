"""Day41 Step2：Gateway 多 provider 降级测试（注入假客户端）。

验证三条规则：
1. 主 provider 5xx → 自动切 fallback，且结果 provider 记为 fallback。
2. 主 provider 401（我们的问题）→ 不降级，直接抛 `llm_auth_failed`。
3. 主 + fallback 全部失败 → 抛 `LLMUnavailable`。

说明：不用 respx 拦截，因为 openai>=3 的 SDK 内部使用 `httpx2`（非 `httpx`），
respx 的默认 patcher 无法接管其传输层；这里沿用 `test_llm_gateway.py` 的
「注入假客户端」模式，通过 `client=` / `fallback_client=` 注入 `FakeCompletions`。
"""

from types import SimpleNamespace

import httpx
import pytest
from openai import AuthenticationError, InternalServerError

from app.core.config import Settings
from app.core.errors import AppError
from app.llm.gateway import LLMGateway, LLMUnavailable

FAKE_KEY = "sk-test-should-never-leak"
REQ = httpx.Request("POST", "https://llm.invalid/chat/completions")
MSGS = [{"role": "user", "content": "hi"}]


def ok_resp(text="ok"):
    return SimpleNamespace(
        model="fake-model",
        usage=SimpleNamespace(prompt_tokens=5, completion_tokens=1, total_tokens=6),
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
    )


class FakeCompletions:
    def __init__(self, outcomes):
        self.outcomes, self.calls = list(outcomes), 0

    async def create(self, **kwargs):
        self.calls += 1
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


def make_gateway(primary_outcomes, fallback_outcomes):
    settings = Settings(
        _env_file=None,
        llm_provider="deepseek",
        deepseek_api_key=FAKE_KEY,
        llm_max_attempts=1,  # 免等待，也让降级路径最短
        llm_fallback_base_url="http://fallback.test/v1",
        llm_fallback_model="m",
    )
    primary = FakeCompletions(primary_outcomes)
    fallback = FakeCompletions(fallback_outcomes)
    gw = LLMGateway(
        settings,
        client=SimpleNamespace(chat=SimpleNamespace(completions=primary)),
        backoff_s=0,
        fallback_client=SimpleNamespace(chat=SimpleNamespace(completions=fallback)),
    )
    return gw, primary, fallback


@pytest.mark.asyncio
async def test_fallback_on_500():
    gw, primary, fallback = make_gateway(
        [InternalServerError("boom", response=httpx.Response(500, request=REQ), body=None)],
        [ok_resp()],
    )
    res = await gw.chat(MSGS)
    assert (res.content, res.provider) == ("ok", "fallback")
    assert primary.calls == 1 and fallback.calls == 1


@pytest.mark.asyncio
async def test_auth_error_does_not_fallback():
    gw, primary, fallback = make_gateway(
        [AuthenticationError("bad key", response=httpx.Response(401, request=REQ), body=None)],
        [ok_resp()],
    )
    with pytest.raises(AppError) as ei:
        await gw.chat(MSGS)
    assert ei.value.code == "llm_auth_failed"
    assert primary.calls == 1 and fallback.calls == 0


@pytest.mark.asyncio
async def test_all_down_raises():
    gw, primary, fallback = make_gateway(
        [InternalServerError("boom", response=httpx.Response(500, request=REQ), body=None)],
        [InternalServerError("boom", response=httpx.Response(503, request=REQ), body=None)],
    )
    with pytest.raises(LLMUnavailable):
        await gw.chat(MSGS)
    assert primary.calls == 1 and fallback.calls == 1
