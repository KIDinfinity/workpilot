"""Agent 循环的数据模型：计划 / 决策 / 工具调用 / 观察 / 事件 / 状态。

纯数据，不持有任何 I/O。W11 迁移 LangGraph 时这些模型就是节点之间的契约。
"""

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.tools.registry import SourceRef


class PlanStep(BaseModel):
    id: int
    goal: str = Field(..., max_length=200)
    suggested_tool: str | None = None


class Plan(BaseModel):
    steps: list[PlanStep] = Field(..., min_length=1, max_length=6)


class Decision(BaseModel):
    action: Literal["continue", "replan", "finish"]
    reason: str = Field(..., max_length=300)


class ToolCallReq(BaseModel):
    tool: str
    args_json: str

    def key(self) -> str:
        """同一工具 + 同一参数的去重指纹（参数按 key 排序后 sha1）。"""
        norm = json.dumps(json.loads(self.args_json or "{}"), sort_keys=True, ensure_ascii=False)
        return hashlib.sha1(f"{self.tool}:{norm}".encode()).hexdigest()


class Observation(BaseModel):
    step_id: int
    tool: str | None = None
    args: dict[str, Any] = Field(default_factory=dict)
    ok: bool
    content: str = ""
    error: str | None = None
    latency_ms: int = 0
    sources: list[SourceRef] = Field(default_factory=list)


EventType = Literal[
    "plan",
    "step_start",
    "tool_call",
    "tool_result",
    "decision",
    "report",
    "approval_required",
    "done",
    "error",
]


class AgentEvent(BaseModel):
    type: EventType
    run_id: str
    seq: int
    data: dict[str, Any] = Field(default_factory=dict)
    usage: dict[str, float] | None = None  # {"tokens": 812, "cost_cny": 0.0011}
    ts: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AgentState(BaseModel):
    task: str
    plan: Plan | None = None
    current: int = 0
    observations: list[Observation] = Field(default_factory=list)
    step_count: int = 0
    replans: int = 0
    tokens_used: int = 0
    cost_cny: float = 0.0
    seen_calls: dict[str, int] = Field(default_factory=dict)
    final: str | None = None
    stop_reason: str | None = None
    history: str = ""  # W12 Day43：注入 planner / synthesizer 提示词的对话历史
    memories: list[str] = Field(default_factory=list)  # W12 Day44：recall 检索到的长期记忆（注入提示词）


# ===== 研究报告（Day38）：来源由系统登记，模型只引用编号 =====


class Finding(BaseModel):
    """单条发现：结论 + 引用来源编号（如 ["S1", "S3"]）。"""

    claim: str = Field(..., max_length=400)
    sources: list[str] = Field(default_factory=list)


class ResearchReportDraft(BaseModel):
    """LLM 只产出这一层：不含真实来源，只有编号引用。"""

    title: str
    summary: str = Field(..., description="先给结论，3–5 句")
    findings: list[Finding] = Field(..., min_length=1, max_length=8)
    conflicts: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)


class ReportSource(BaseModel):
    """来源表的一行：编号 → 真实出处，映射由代码根据工具结果生成。"""

    id: str  # S1
    kind: Literal["kb", "web", "gitea"]
    ref: str  # chunk_id / url / repo:path
    title: str = ""


class ResearchReport(ResearchReportDraft):
    """代码组装后的最终报告：在 draft 基础上回填真实来源表。

    注意：draft 要求 ≥1 条 finding，但校验后可能全部因无可靠来源降级为
    open_questions，故最终报告的 findings 允许为空（信息不足时如实呈现）。
    """

    findings: list[Finding] = Field(default_factory=list, max_length=8)
    sources: list[ReportSource] = Field(default_factory=list)
