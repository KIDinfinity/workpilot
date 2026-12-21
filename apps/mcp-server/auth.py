"""MCP Server 侧 HTTP 鉴权中间件（Day47）。

纯 ASGI 中间件（不破坏 SSE 流）：Bearer token 常量时间比较，
失败返回 401 + ``WWW-Authenticate: Bearer``；lifespan 直接透传。

token 通过 ``MCP_HTTP_TOKEN`` 传入，长度必须 ≥32，否则拒绝启动（fail-fast）。
"""

import hmac

from starlette.responses import JSONResponse


class BearerAuthMiddleware:
    def __init__(self, app, token: str):
        if not token or len(token) < 32:
            raise ValueError("MCP_HTTP_TOKEN 未设置或少于 32 字符，拒绝启动")
        self.app = app
        self.expected = f"Bearer {token}".encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            got = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(got, self.expected):      # 常量时间比较
                resp = JSONResponse({"error": "unauthorized"}, status_code=401,
                                    headers={"WWW-Authenticate": "Bearer"})
                await resp(scope, receive, send)
                return
        await self.app(scope, receive, send)                     # lifespan 直接透传
