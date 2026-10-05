from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from app.llm.gateway import LLMGateway
from app.llm.schemas import ChatRequest, ChatResult

router = APIRouter(prefix="/v1", tags=["llm"])


def get_gateway(request: Request) -> LLMGateway:
    return request.app.state.gateway


@router.post("/chat", response_model=ChatResult)
async def chat(body: ChatRequest, gw: Annotated[LLMGateway, Depends(get_gateway)]) -> ChatResult:
    kw: dict[str, Any] = {"temperature": body.temperature}
    if body.max_tokens:
        kw["max_tokens"] = body.max_tokens
    return await gw.chat([m.model_dump() for m in body.messages], **kw)
