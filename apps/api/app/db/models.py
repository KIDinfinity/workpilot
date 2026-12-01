"""Day24 会话历史 + 反馈数据模型。

三张表：conversation（会话）/ message（消息）/ feedback（一条答案一个反馈，再评即更新）。
字段按 SQLModel 约定用 `table=True` 声明；JSON 列存字符串，保持只读快照、不参与查询。
"""

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlmodel import Field, SQLModel


def new_id() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(UTC)


class Conversation(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    title: str = Field(default="新会话", max_length=200)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow, index=True)


class Message(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    conversation_id: str = Field(foreign_key="conversation.id", index=True)
    role: str = Field(max_length=16)  # user / assistant
    content: str
    citations_json: str | None = None  # json.dumps(list[Citation])
    usage_json: str | None = None  # tokens / cost / latency（W3 计量结果）
    created_at: datetime = Field(default_factory=utcnow)


class FeedbackRating(StrEnum):
    up = "up"
    down = "down"


class FeedbackReason(StrEnum):
    wrong = "wrong"  # 答案事实错误
    no_citation = "no_citation"  # 没有引用 / 引用对不上
    irrelevant = "irrelevant"  # 答非所问 / 检索跑偏
    incomplete = "incomplete"  # 不完整
    other = "other"


class Feedback(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    # 一条消息一个反馈，再评即更新
    message_id: str = Field(foreign_key="message.id", unique=True, index=True)
    rating: FeedbackRating
    reason: FeedbackReason | None = None
    comment: str | None = Field(default=None, max_length=1000)
    created_at: datetime = Field(default_factory=utcnow)


class KBDocument(SQLModel, table=True):
    """知识库文档（Day25）：上传 → 后台解析入库的元数据与状态机。"""

    __tablename__ = "kb_document"
    id: str = Field(default_factory=new_id, primary_key=True)
    filename: str = Field(max_length=200)
    object_key: str | None = None  # MinIO 中的 key
    size: int = 0
    status: str = Field(default="pending", index=True)  # pending / processing / ready / failed
    error: str | None = Field(default=None, max_length=500)
    chunks: int = 0
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


# ===== Agent 运行记录（Day38）=====
# 一次把 W11–W12 要用的可空字段加上，避免 SQLite 无迁移时改表。


class AgentRun(SQLModel, table=True):
    """一次 Agent 运行：任务 → 状态 → 报告，可按 run_id 回放全部步骤。"""

    id: str = Field(primary_key=True)
    task: str
    status: str = "running"  # running | succeeded | failed | waiting_approval
    agent_version: str = "v0"
    conversation_id: str | None = Field(default=None, index=True)  # W12 Day43 使用
    pending_action: str | None = None  # W12 Day45 使用（JSON 文本）
    stop_reason: str | None = None
    total_tokens: int = 0
    cost_cny: float = 0.0
    report_md: str | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime | None = None


class AgentStep(SQLModel, table=True):
    """一次运行的单个事件：payload 存 AgentEvent.model_dump_json() 的只读快照。"""

    id: int | None = Field(default=None, primary_key=True)
    run_id: str = Field(foreign_key="agentrun.id", index=True)
    seq: int
    type: str
    payload: str
    created_at: datetime = Field(default_factory=utcnow)
