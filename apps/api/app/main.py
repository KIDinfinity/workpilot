import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agent.graph import build_graph
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import setup_logging
from app.core.middleware import RequestIdMiddleware
from app.db.session import init_db
from app.llm.gateway import LLMGateway
from app.routes import agent, ask, chat, conversations, health, kb, structured


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    init_db()  # 启动建表（只建不存在的表；W19 换 Alembic）
    app.state.gateway = LLMGateway(settings)  # 进程级单例，复用 HTTP 连接池
    # Day41：SQLite checkpointer，供 agent_graph 断点续跑；Day43：thread_id = conversation_id
    async with AsyncSqliteSaver.from_conn_string(settings.checkpoint_db) as saver:
        app.state.agent_graph = build_graph(checkpointer=saver)
        yield
    await app.state.gateway.aclose()


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_json)
    for noisy in ("httpx", "openai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    app = FastAPI(title="WorkPilot API", version=settings.app_version, lifespan=lifespan)
    register_error_handlers(app)
    app.add_middleware(RequestIdMiddleware)
    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(structured.router)
    app.include_router(ask.router)
    app.include_router(kb.router)
    app.include_router(conversations.router)
    app.include_router(agent.router)
    return app


app = create_app()
