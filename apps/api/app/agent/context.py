"""会话记忆与上下文压缩（W12 Day43）。

thread_id 绑定 conversation 后，同一 thread 的多轮调用共享 checkpoint 状态：`messages`
保存「用户任务 + 最终报告」的对话历史，`summary` 保存更早对话的滚动摘要。历史超过 token
预算时由 `summarize` 节点压缩：旧消息 → 摘要，最近 `KEEP_LAST` 条保留原文。

token 计数用 tiktoken 的 `cl100k_base` 近似（DeepSeek 分词器不同，误差可接受），
只用于触发压缩的阈值判断，预算已留余量。
"""

import tiktoken
from langchain_core.messages import AnyMessage, RemoveMessage

from app.core.config import settings
from app.llm.gateway import LLMGateway
from app.llm.prompts import load_prompt

_enc = tiktoken.get_encoding("cl100k_base")
HISTORY_TOKEN_BUDGET = 3000  # 超过即压缩（DeepSeek 上下文远大于此，控制的是成本与注意力）
KEEP_LAST = 4  # 保留最近 4 条原文（约 2 轮）

gateway = LLMGateway(settings)


def count_tokens(msgs: list[AnyMessage]) -> int:
    return sum(len(_enc.encode(str(m.content))) + 4 for m in msgs)


def history_for_prompt(st: dict, per_msg_limit: int = 3000) -> str:
    parts = [f"【更早对话摘要】\n{st['summary']}"] if st.get("summary") else []
    for m in st.get("messages", [])[:-1][-KEEP_LAST:]:  # 去掉最后一条（就是当前任务）
        role = "用户" if m.type == "human" else "WorkPilot"
        parts.append(f"【{role}】\n{str(m.content)[:per_msg_limit]}")
    return "\n\n".join(parts) or "（无）"


async def summarize_text(old_summary: str, msgs: list[AnyMessage]) -> str:
    convo = "\n".join(f"{m.type}: {str(m.content)[:2000]}" for m in msgs)
    res = await gateway.chat(
        [
            {"role": "system", "content": load_prompt("summarizer.v1").body},
            {
                "role": "user",
                "content": f"已有摘要：\n{old_summary or '（无）'}\n新增对话：\n{convo}",
            },
        ]
    )
    return res.content


async def summarize_node(st: dict) -> dict:
    msgs = st.get("messages", [])
    if len(msgs) <= KEEP_LAST or count_tokens(msgs) <= HISTORY_TOKEN_BUDGET:
        return {}
    old, _ = msgs[:-KEEP_LAST], msgs[-KEEP_LAST:]
    summary = await summarize_text(st.get("summary", ""), old)
    return {"summary": summary, "messages": [RemoveMessage(id=m.id) for m in old]}
