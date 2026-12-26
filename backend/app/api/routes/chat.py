"""Streaming LangGraph ordering agent endpoint (simple SSE JSON events)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import stream_chat_turn
from app.api.deps import bearer_scheme, get_current_user, get_session
from app.core.config import settings
from app.core.limiter import limiter
from app.models import User
from app.schemas.chat import (
    ChatContextOut,
    ChatFeedbackOut,
    ChatFeedbackRequest,
    ChatRequest,
    TranscribeResponse,
    TtsRequest,
)
from app.services.context_service import build_food_context
from app.services.feedback_service import record_chat_feedback
from app.services.voice_service import synthesize_speech, transcribe_audio

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.get("/context", response_model=ChatContextOut)
async def read_chat_context(
    current_user: Annotated[User, Depends(get_current_user)],
) -> ChatContextOut:
    """Return current local meal period and optional cached weather summary (no secrets)."""
    ctx = await build_food_context(current_user)
    return ctx.to_out()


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


@router.post("/transcribe", response_model=TranscribeResponse)
@limiter.limit("30/minute")
async def transcribe_voice_input(
    request: Request,
    _current_user: Annotated[User, Depends(get_current_user)],
    file: Annotated[UploadFile, File(...)],
) -> TranscribeResponse:
    """Convert uploaded voice audio (English / Hinglish) into Roman-script text in memory."""
    del request
    audio_bytes = await file.read(settings.voice_max_audio_bytes + 1)
    return await transcribe_audio(
        audio_bytes,
        content_type=file.content_type,
        filename=file.filename,
    )


@router.post("/tts")
@limiter.limit("30/minute")
async def synthesize_voice_output(
    request: Request,
    payload: TtsRequest,
    _current_user: Annotated[User, Depends(get_current_user)],
) -> Response:
    """Optional server-side neural TTS endpoint (returns WAV audio when enabled)."""
    del request
    audio_bytes, media_type = await synthesize_speech(
        payload.text,
        language_hint=payload.language_hint,
    )
    return Response(
        content=audio_bytes,
        media_type=media_type,
        headers={"Cache-Control": "no-store"},
    )
