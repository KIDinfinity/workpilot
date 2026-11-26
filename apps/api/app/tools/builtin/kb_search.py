"""kb_search：检索 WorkPilot 知识库（团队规范 / 项目文档 / ADR / 运行手册）。

问题涉及「我们 / 团队 / 本项目」的约定、规范、历史决策时优先使用。
复用 phase_01 的 ``app.rag.retrieve.search``（async，返回 list[Hit]）。
"""

from pydantic import BaseModel, Field

from app.rag import retrieve
from app.tools.common import clip, wrap_untrusted
from app.tools.registry import SourceRef, ToolOutput, register


class KBSearchArgs(BaseModel):
    query: str = Field(..., min_length=2, max_length=300, description="完整的自然语言检索问题")
    top_k: int = Field(5, ge=1, le=8)


@register(
    name="kb_search",
    args_model=KBSearchArgs,
    timeout_s=15,
    description="检索 WorkPilot 知识库（团队规范、项目文档、ADR、运行手册）。"
    "问题涉及『我们/团队/本项目』的约定、规范、历史决策时优先使用。",
)
async def kb_search(args: KBSearchArgs) -> ToolOutput:
    hits = await retrieve.search(args.query, top_k=args.top_k)
    lines = [f"[{h.chunk_id}] 《{h.title}》\n{h.text[:600]}" for h in hits]
    return ToolOutput(
        text=wrap_untrusted("kb", clip("\n\n".join(lines) or "（知识库无相关结果）")),
        sources=[SourceRef(kind="kb", ref=h.chunk_id, title=h.title) for h in hits],
    )
