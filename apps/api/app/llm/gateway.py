import logging
import time
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    RateLimitError,
)
from tenacity import AsyncRetrying, retry_if_exception, stop_after_attempt, wait_exponential

from app.core.config import Settings
from app.core.errors import AppError
from app.llm.schemas import ChatResult, Usage

log = logging.getLogger("workpilot.llm")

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


class LLMGateway:
    def __init__(self, settings: Settings, client: Any | None = None, backoff_s: float = 0.5):
        self.model = settings.llm_model_name
        self.max_attempts = settings.llm_max_attempts
        self.backoff_s = backoff_s  # 测试传 0，免等待
        self._extra_body = settings.llm_extra_body  # 供应商额外字段（豆包默认关思考）
        self._client = client or AsyncOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key.get_secret_value(),
            timeout=settings.llm_timeout_s,
            max_retries=0,  # 关掉 SDK 自带重试，统一由 tenacity 控制
        )

    async def chat(self, messages: list[dict[str, str]], **kw: Any) -> ChatResult:
        start, attempts = time.perf_counter(), 0
        try:
            async for attempt in AsyncRetrying(
                stop=stop_after_attempt(self.max_attempts),
                wait=wait_exponential(multiplier=self.backoff_s, max=8),
                retry=retry_if_exception(_retryable),
                reraise=True,  # 用尽后抛原始异常，而不是 tenacity.RetryError
            ):
                with attempt:
                    attempts = attempt.retry_state.attempt_number
                    resp = await self._client.chat.completions.create(
                        model=self.model, messages=messages, extra_body=self._extra_body, **kw
                    )
        except Exception as e:
            ms = int((time.perf_counter() - start) * 1000)
            for exc_type, code, msg, status in _ERROR_MAP:
                if isinstance(e, exc_type):
                    log.warning(
                        "llm_call status=error code=%s model=%s attempts=%d latency_ms=%d",
                        code,
                        self.model,
                        attempts,
                        ms,
                    )
                    raise AppError(code, msg, status) from e
            raise
        ms = int((time.perf_counter() - start) * 1000)
        usage = resp.usage
        result = ChatResult(
            content=resp.choices[0].message.content or "",
            model=resp.model,
            usage=Usage(
                prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
                completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
                total_tokens=getattr(usage, "total_tokens", 0) or 0,
                cache_hit_tokens=getattr(usage, "prompt_cache_hit_tokens", 0) or 0,
            ),
            latency_ms=ms,
        )
        log.info(
            "llm_call status=ok model=%s attempts=%d latency_ms=%d prompt_tokens=%d "
            "completion_tokens=%d",
            result.model,
            attempts,
            ms,
            result.usage.prompt_tokens,
            result.usage.completion_tokens,
        )
        return result  # 注意：日志只记元数据，不记 messages 内容与 key

    async def aclose(self) -> None:
        await self._client.close()
