from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class AppError(Exception):
    """可预期错误：对外只暴露 code + message，不带堆栈、上游原文和密钥。"""

    def __init__(self, code: str, message: str, status_code: int = 500) -> None:
        super().__init__(message)
        self.code, self.message, self.status_code = code, message, status_code


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _handle(_: Request, exc: AppError) -> JSONResponse:
        body = {"error": {"code": exc.code, "message": exc.message}}
        return JSONResponse(status_code=exc.status_code, content=body)
