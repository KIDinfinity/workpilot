import logging
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    RateLimitError,
)
from openai.types.chat import ChatCompletionMessage
from tenacity import AsyncRetrying, retry_if_exception, stop_after_attempt, wait_exponential

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import request_id_var
from app.llm.pricing import calc_cost, estimate_tokens
from app.llm.schemas import ChatResult, Usage
from app.llm.usage_log import log_call

log = logging.getLogger("workpilot.llm")


def _rid() -> str:
    """读 W7 的 request_id contextvar 关联一次运行的多次 LLM 调用；未设置时退化为独立 uuid。"""
    rid = request_id_var.get()
    return rid if rid not in ("", "-") else uuid.uuid4().hex[:12]

# 顺序重要：子类在前（APITimeoutError ⊂ APIConnectionError；Auth/RateLimit ⊂ APIStatusError）
_ERROR_MAP = [
    (APITimeoutError, "llm_timeout", "上游模型响应超时", 504),
    (AuthenticationError, "llm_auth_failed", "上游鉴权失败，请检查 LLM_API_KEY 配置", 502),
    (RateLimitError, "llm_rate_limited", "上游限流，请稍后重试", 503),
    (APIConnectionError, "llm_unavailable", "无法连接上游模型", 502),
    (APIStatusError, "llm_upstream_error", "上游模型返回错误", 502),
]


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, (APITimeoutError, APIConnectionError, RateLimitError)):
        return True
    return isinstance(exc, APIStatusError) and exc.status_code >= 500


class LLMUnavailable(AppError):
    """所有 LLM provider 都已重试并失败；上层（节点 RetryPolicy）不应再重试，应快速失败。"""

    def __init__(self, message: str = "all llm providers failed") -> None:
        super().__init__("llm_unavailable", message, 503)


@dataclass
class Provider:
    """单个 LLM provider：名称 + 独立 OpenAI 兼容客户端（SDK 重试已关闭）。"""

    name: str
    base_url: str
    api_key: str
    model: str
    timeout_s: float
    extra_body: dict[str, Any] | None = None
    client: Any | None = None

    def __post_init__(self) -> None:
        if self.client is None:
            self.client = AsyncOpenAI(
                base_url=self.base_url,
                api_key=self.api_key,
                timeout=self.timeout_s,
                max_retries=0,  # 重试统一由 tenacity 控制，避免叠加
            )


@dataclass
class ToolChatResult:
    """单轮工具调用的返回：保留原始 message（含 .content / .tool_calls）。"""

    message: ChatCompletionMessage  # openai.types.chat；含 .content / .tool_calls
    total_tokens: int
    cost_cny: float | None


class LLMGateway:
    def __init__(
        self,
        settings: Settings,
        client: Any | None = None,
        backoff_s: float = 0.5,
        fallback_client: Any | None = None,
    ):
        self.max_attempts = settings.llm_max_attempts
        self.backoff_s = backoff_s  # 测试传 0，免等待
        self.temperature = settings.llm_temperature  # 未显式传 temperature 时的默认采样温度
        self.providers = self._build_providers(settings, client, fallback_client)
        # 主 provider 的引用保留给 stream 与日志等单 provider 场景（向后兼容）
        primary = self.providers[0]
        self.model = primary.model
        self.timeout = primary.timeout_s
        self._client = primary.client

    def _build_providers(
        self, settings: Settings, client: Any | None, fallback_client: Any | None
    ) -> list[Provider]:
        providers = [
            Provider(
                name=settings.llm_provider,
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key.get_secret_value(),
                model=settings.llm_model_name,
                timeout_s=settings.llm_timeout_s,
                extra_body=settings.llm_extra_body,
                client=client,
            )
        ]
        # 配置了 LLM_FALLBACK_BASE_URL + LLM_FALLBACK_MODEL 才启用降级
        if settings.llm_fallback_base_url and settings.llm_fallback_model:
            key = (
                settings.llm_fallback_api_key.get_secret_value()
                if settings.llm_fallback_api_key
                else "ollama"
            )
            providers.append(
                Provider(
                    name="fallback",
                    base_url=settings.llm_fallback_base_url,
                    api_key=key,
                    model=settings.llm_fallback_model,
                    timeout_s=settings.llm_timeout_s,
                    client=fallback_client,
                )
            )
        return providers

    async def _call_provider(self, p: Provider, messages: list[dict[str, str]], **kw: Any) -> tuple[Any, int]:
        """单个 provider 的带重试调用，返回 (原始响应, 尝试次数)。用尽后抛原始异常。"""
        attempts = 0
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(self.max_attempts),
            wait=wait_exponential(multiplier=self.backoff_s, max=8),
            retry=retry_if_exception(_retryable),
            reraise=True,
        ):
            with attempt:
                attempts = attempt.retry_state.attempt_number
                kw.setdefault("temperature", self.temperature)  # 未显式传时用默认温度
                resp = await p.client.chat.completions.create(
                    model=p.model, messages=messages, extra_body=p.extra_body, **kw
                )
        return resp, attempts

    @staticmethod
    def _raise_normalized(e: Exception, model: str, provider: str, attempts: int, ms: int) -> None:
        for exc_type, code, msg, status in _ERROR_MAP:
            if isinstance(e, exc_type):
                log.warning(
                    "llm_call status=error code=%s model=%s provider=%s attempts=%d latency_ms=%d",
                    code, model, provider, attempts, ms,
                )
                raise AppError(code, msg, status) from e
        raise e

    async def _create(self, messages: list[dict[str, str]], **kw: Any) -> tuple[Any, int, int, str]:
        """带重试 / 降级 / 错误归一化的底层调用，返回 (原始响应, 尝试次数, 耗时 ms, provider)。"""
        start = time.perf_counter()
        last: BaseException | None = None
        for i, p in enumerate(self.providers):
            try:
                resp, attempts = await self._call_provider(p, messages, **kw)
            except Exception as e:
                if _retryable(e):
                    # 超时/连接/429/5xx：换备用 provider（降级）
                    last = e
                    log.warning(
                        "llm_fallback provider=%s error=%s", p.name, type(e).__name__
                    )
                    continue
                ms = int((time.perf_counter() - start) * 1000)
                # 400/401 等「我们的问题」：不降级，立即归一化抛出
                self._raise_normalized(e, p.model, p.name, 1, ms)
            ms = int((time.perf_counter() - start) * 1000)
            if i > 0:
                log.warning("llm_fallback_used provider=%s reason=%s", p.name, type(last).__name__)
            return resp, attempts, ms, p.name
        ms = int((time.perf_counter() - start) * 1000)
        log.error(
            "llm_all_providers_failed error=%s latency_ms=%d", type(last).__name__, ms
        )
        raise LLMUnavailable() from last

    @staticmethod
    def _usage(raw: Any) -> Usage:
        return Usage(
            prompt_tokens=getattr(raw, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(raw, "completion_tokens", 0) or 0,
            total_tokens=getattr(raw, "total_tokens", 0) or 0,
            cache_hit_tokens=getattr(raw, "prompt_cache_hit_tokens", 0) or 0,
        )

    async def chat(self, messages: list[dict[str, str]], **kw: Any) -> ChatResult:
        resp, attempts, ms, provider = await self._create(messages, **kw)
        usage = self._usage(resp.usage)
        result = ChatResult(
            content=resp.choices[0].message.content or "",
            model=resp.model,
            usage=usage,
            latency_ms=ms,
            request_id=_rid(),
            provider=provider,
        )
        result.cost = calc_cost(result.usage)
        log_call(result, stream=False, provider=provider)
        log.info(
            "llm_call status=ok model=%s provider=%s attempts=%d latency_ms=%d prompt_tokens=%d "
            "completion_tokens=%d request_id=%s cost=%s",
            result.model,
            provider,
            attempts,
            ms,
            result.usage.prompt_tokens,
            result.usage.completion_tokens,
            result.request_id,
            result.cost,
        )
        return result  # 注意：日志只记元数据，不记 messages 内容与 key

    async def chat_with_tools(
        self,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]],
        tool_choice: str = "auto",
        **kw: Any,
    ) -> ToolChatResult:
        """带工具的单轮调用：只透传 tools / tool_choice，复用 _create 的重试 / 计费 / 日志。"""
        resp, attempts, ms, provider = await self._create(
            messages, tools=tools, tool_choice=tool_choice, **kw
        )
        usage = self._usage(resp.usage)
        cost = calc_cost(usage)
        result = ChatResult(
            content=resp.choices[0].message.content or "",
            model=resp.model,
            usage=usage,
            latency_ms=ms,
            request_id=_rid(),
            provider=provider,
        )
        result.cost = cost
        log_call(result, stream=False, provider=provider)
        log.info(
            "llm_call_tools status=ok model=%s provider=%s attempts=%d latency_ms=%d total_tokens=%d "
            "request_id=%s cost=%s tool_choice=%s",
            result.model,
            provider,
            attempts,
            ms,
            usage.total_tokens,
            result.request_id,
            cost,
            tool_choice,
        )
        return ToolChatResult(resp.choices[0].message, usage.total_tokens, cost)

    async def stream(self, messages: list[dict[str, str]], **extra: Any) -> AsyncIterator[dict]:
        rid, t0, ttft = _rid(), time.perf_counter(), None
        # 流式不走自动重试：首 token 后无法回滚
        extra.setdefault("temperature", self.temperature)
        resp = await self._client.chat.completions.create(
            model=self.model, messages=messages, stream=True,
            stream_options={"include_usage": True}, timeout=self.timeout, **extra)
        parts, raw_usage = [], None
        async for chunk in resp:
            if chunk.usage:
                raw_usage = chunk.usage
            if chunk.choices and chunk.choices[0].delta.content:
                if ttft is None:
                    ttft = int((time.perf_counter() - t0) * 1000)
                parts.append(chunk.choices[0].delta.content)
                yield {"type": "token", "text": parts[-1]}
        content = "".join(parts)
        if raw_usage:
            usage = Usage(
                prompt_tokens=raw_usage.prompt_tokens,
                completion_tokens=raw_usage.completion_tokens,
                total_tokens=raw_usage.total_tokens,
                cache_hit_tokens=getattr(raw_usage, "prompt_cache_hit_tokens", 0) or 0,
            )
        else:                                                       # 不支持 include_usage 时估算
            p = sum(estimate_tokens(m["content"]) for m in messages)
            c = estimate_tokens(content)
            usage = Usage(prompt_tokens=p, completion_tokens=c, total_tokens=p + c)
        result = ChatResult(content=content, model=self.model, usage=usage, request_id=rid,
                            latency_ms=int((time.perf_counter() - t0) * 1000), ttft_ms=ttft,
                            cost=calc_cost(usage), usage_estimated=raw_usage is None)
        log_call(result, stream=True)
        log.info(
            "llm_stream status=ok model=%s latency_ms=%d ttft_ms=%d prompt_tokens=%d "
            "completion_tokens=%d request_id=%s cost=%s estimated=%s",
            result.model,
            result.latency_ms,
            result.ttft_ms,
            result.usage.prompt_tokens,
            result.usage.completion_tokens,
            result.request_id,
            result.cost,
            result.usage_estimated,
        )
        yield {"type": "done", "result": result}

    async def aclose(self) -> None:
        for p in self.providers:
            await p.client.close()
