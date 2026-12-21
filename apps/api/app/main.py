import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from qdrant_client import AsyncQdrantClient

from app.agent import memory
from app.agent.graph import build_graph
from app.agent.memory import MemoryStore
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import setup_logging
from app.core.middleware import RequestIdMiddleware
from app.db.session import init_db
from app.llm.gateway import LLMGateway
from app.rag.embedding import embedder
from app.routes import agent, ask, chat, conversations, health, kb, memories, structured, tools
from app.tools.mcp_client import FS_READ_ONLY, MCPToolset

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    init_db()  # 启动建表（只建不存在的表；W19 换 Alembic）
    app.state.gateway = LLMGateway(settings)  # 进程级单例，复用 HTTP 连接池

    # Day44：长期记忆 store（Qdrant memories_default），embedding 复用 bge-m3 单条适配
    async def embed_one(t: str) -> list[float]:
        return (await embedder.embed([t]))[0]

    memory_store = MemoryStore(
        AsyncQdrantClient(url=settings.qdrant_url),
        embed_one,
        workspace=settings.workspace,
        dim=settings.embed_dim,
    )
    await memory_store.ensure()
    memory.set_store(memory_store)
    app.state.memory_store = memory_store

    # Day47：外部 MCP 只读工具（ext.fs.*），仅当配置了 MCP_FS_ROOT 才启用
    mcp_toolset: MCPToolset | None = None
    if settings.mcp_fs_root:
        from mcp import StdioServerParameters

        mcp_toolset = MCPToolset(
            namespace="ext.fs",
            params=StdioServerParameters(
                command="npx", args=["-y", "@modelcontextprotocol/server-filesystem", settings.mcp_fs_root],
                env=None),
            allow=FS_READ_ONLY,
        )
        try:
            registered = await mcp_toolset.start()
            logger.info("mcp ext.fs tools registered: %s", registered)
        except Exception:
            # 外部 MCP 子进程起不来只降级为无外部工具，不影响主服务
            logger.exception("mcp ext.fs start failed; running without external tools")
            await mcp_toolset.aclose()
            mcp_toolset = None

    # Day41：SQLite checkpointer，供 agent_graph 断点续跑；Day43：thread_id = conversation_id
    async with AsyncSqliteSaver.from_conn_string(settings.checkpoint_db) as saver:
        app.state.agent_graph = build_graph(checkpointer=saver)
        yield
    if mcp_toolset is not None:
        await mcp_toolset.aclose()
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
    app.include_router(memories.router)
    app.include_router(tools.router)
    return app


app = create_app()
