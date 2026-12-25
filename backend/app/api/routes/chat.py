"""Streaming LangGraph ordering agent endpoint (simple SSE JSON events)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import stream_chat_turn
from app.api.deps import bearer_scheme, get_current_user, get_session
from app.models import User
from app.schemas.chat import ChatFeedbackOut, ChatFeedbackRequest, ChatRequest
from app.services.feedback_service import record_chat_feedback

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("/feedback", response_model=ChatFeedbackOut, status_code=status.HTTP_201_CREATED)
async def submit_chat_feedback(
    payload: ChatFeedbackRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ChatFeedbackOut:
    """Persist thumbs up (+1) or thumbs down (-1) feedback for a Genie reply."""
    return await record_chat_feedback(session, current_user, payload)


@router.post("")
async def chat_stream(
    payload: ChatRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> StreamingResponse:
    """Run one turn of the LangGraph agent and stream SSE JSON events.

    Events: text, tool_call, tool_result, preview, done, error.
    """
    bearer_token = credentials.credentials if credentials else ""
    thread_id = payload.thread_id or f"{current_user.id}:{uuid.uuid4()}"

    return StreamingResponse(
        stream_chat_turn(
            user=current_user,
            bearer_token=bearer_token,
            thread_id=thread_id,
            message=payload.message.strip() if payload.message else None,
            approve=payload.approve,
            ack_high_value=payload.ack_high_value,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
