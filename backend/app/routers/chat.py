"""Chat endpoints: JSON and SSE streaming."""

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.config import Settings
from app.deps import (
    get_db,
    get_embeddings_service,
    get_llm_service,
    get_owner_id,
    get_settings_dep,
    rate_limit_chat,
)
from app.schemas import ChatRequest, ChatResponse
from app.services.embeddings import Embeddings
from app.services.llm import LLM, LLMError
from app.services.rag import answer_question, stream_answer

router = APIRouter(tags=["chat"])


@router.post(
    "/api/chat",
    response_model=ChatResponse,
    dependencies=[Depends(rate_limit_chat)],
)
def chat(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    embeddings: Embeddings = Depends(get_embeddings_service),
    llm: LLM = Depends(get_llm_service),
    settings: Settings = Depends(get_settings_dep),
    owner_id: str = Depends(get_owner_id),
) -> ChatResponse:
    try:
        result = answer_question(
            db, embeddings, llm, settings, owner_id, payload.message, payload.history
        )
    except LLMError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return ChatResponse(**result)


@router.post("/api/chat/stream", dependencies=[Depends(rate_limit_chat)])
def chat_stream(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    embeddings: Embeddings = Depends(get_embeddings_service),
    llm: LLM = Depends(get_llm_service),
    settings: Settings = Depends(get_settings_dep),
    owner_id: str = Depends(get_owner_id),
) -> StreamingResponse:
    def events():
        for event in stream_answer(
            db, embeddings, llm, settings, owner_id, payload.message, payload.history
        ):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
