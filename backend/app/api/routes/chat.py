"""Streaming LangGraph ordering agent endpoint (simple SSE JSON events)."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import format_sse, stream_chat_turn
from app.api.deps import bearer_scheme, get_current_user, get_session
from app.core.config import settings
from app.core.db import AsyncSessionLocal
from app.core.errors import AppError
from app.core.limiter import limiter
from app.core.rate_limit import RateLimitDecision, enforce_rate_limit
from app.guardrails import ErrorCode
from app.guardrails.codes import status_for_code
from app.models import User
from app.schemas.chat import (
    ChatContextOut,
    ChatFeedbackOut,
    ChatFeedbackRequest,
    ChatRequest,
    ChatSuggestionsOut,
    ChatSuggestionsRequest,
    TranscribeResponse,
    TtsRequest,
)
from app.services.chat_idempotency_service import (
    claim_chat_request,
    compute_request_fingerprint,
    finalize_chat_request,
    is_successful_mutating_tool_event,
)
from app.services.context_service import build_food_context
from app.services.feedback_service import record_chat_feedback
from app.services.order_context import build_orders_context_lines
from app.services.suggestions_service import generate_suggestions
from app.services.voice_service import synthesize_speech, transcribe_audio

router = APIRouter(prefix="/api/chat", tags=["chat"])

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


async def _enforce_chat_rate_limit(
    scope: str,
    user_id: object,
    spec: str,
) -> RateLimitDecision:
    """Per-account budget shared by one chat endpoint; raises 429 with retry details."""
    decision = await enforce_rate_limit(
        f"twiggy:rl:chat:{scope}:{user_id}",
        spec=spec,
    )
    if decision.allowed:
        return decision

    details: dict[str, Any] = {
        "scope": "account",
        "limit": decision.limit,
        "window_seconds": int(decision.window_seconds),
        "remaining": 0,
    }
    message = "You are sending messages a little too quickly. Please wait and try again."
    if decision.retry_after_seconds is not None:
        retry_after = max(1, int(round(decision.retry_after_seconds)))
        details["retry_after_seconds"] = retry_after
        message = (
            f"You are sending messages a little too quickly. "
            f"Please try again in about {retry_after} second{'s' if retry_after != 1 else ''}."
        )
    raise AppError(
        ErrorCode.RATE_LIMITED.value,
        message,
        status_code=status_for_code(ErrorCode.RATE_LIMITED),
        details=details,
    )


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


@router.post("/suggestions", response_model=ChatSuggestionsOut)
async def create_chat_suggestions(
    payload: ChatSuggestionsRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    response: Response,
) -> ChatSuggestionsOut:
    """Return 2-4 contextual follow-up chips, falling back to cart-state suggestions.

    Suggestions have their own per-account budget so they never consume chat budget;
    the client falls back to deterministic chips when this endpoint is rate limited.
    """
    decision = await _enforce_chat_rate_limit(
        "suggestions",
        current_user.id,
        settings.chat_suggestions_rate_limit,
    )
    for header, value in decision.headers().items():
        response.headers[header] = value
    return await generate_suggestions(
        messages=payload.messages,
        has_cart_items=payload.has_cart_items,
        restaurant_name=payload.restaurant_name,
        response_language=payload.response_language,
    )


def _parse_sse_chunk(chunk: str) -> tuple[str, dict[str, Any]] | None:
    event_name = ""
    data_raw = ""
    for line in chunk.strip().splitlines():
        if line.startswith("event:"):
            event_name = line[6:].strip()
        elif line.startswith("data:"):
            data_raw = line[5:].strip()
    if not event_name or not data_raw:
        return None
    try:
        parsed = json.loads(data_raw)
    except json.JSONDecodeError:
        return None
    return (event_name, parsed if isinstance(parsed, dict) else {"value": parsed})


async def _persist_idempotency_result(
    *,
    user_id: uuid.UUID,
    request_id: str,
    status_val: Literal["COMPLETED", "FAILED"],
    events: list[dict[str, Any]],
    mutated: bool,
    error_message: str | None,
) -> None:
    async with AsyncSessionLocal() as db:
        await finalize_chat_request(
            db,
            user_id=user_id,
            request_id=request_id,
            status=status_val,
            events=events,
            mutated=mutated,
            error_message=error_message,
        )


@router.post("")
async def chat_stream(
    payload: ChatRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> StreamingResponse:
    """Run one turn of the LangGraph agent and stream SSE JSON events.

    Supports idempotent retries when `request_id` is supplied: completed turns replay
    their stored SSE events without re-executing tools; partial failures after mutating
    tools replay recorded progress without repeating side effects.
    """
    rate_decision = await _enforce_chat_rate_limit(
        "chat",
        current_user.id,
        settings.chat_rate_limit,
    )
    rate_headers = {**SSE_HEADERS, **rate_decision.headers()}

    bearer_token = credentials.credentials if credentials else ""

    # Server-authoritative view of the user's active orders so Genie can call track_order
    # directly instead of asking which order. Best-effort; never blocks the chat.
    order_lines: list[str] = []
    if payload.approve is None:
        try:
            order_lines = await build_orders_context_lines(session, current_user)
        except Exception:  # pragma: no cover - defensive
            order_lines = []

    thread_id = payload.thread_id or f"{current_user.id}:{uuid.uuid4()}"
    message = payload.message.strip() if payload.message else None
    request_id = payload.request_id.strip() if payload.request_id else None

    if request_id:
        fingerprint = compute_request_fingerprint(
            thread_id=thread_id,
            message=message,
            approve=payload.approve,
            ack_high_value=payload.ack_high_value,
            pending_action=payload.pending_action,
            action_id=payload.action_id,
        )
        claim = await claim_chat_request(
            session,
            user_id=current_user.id,
            request_id=request_id,
            thread_id=thread_id,
            fingerprint=fingerprint,
        )
        if claim.outcome == "replay_completed":
            async def _replay() -> AsyncIterator[str]:
                for ev in claim.events:
                    yield format_sse(str(ev["event"]), dict(ev.get("data") or {}))

            return StreamingResponse(
                _replay(),
                media_type="text/event-stream",
                headers=rate_headers,
            )
        if claim.outcome == "replay_partial":
            async def _replay_partial() -> AsyncIterator[str]:
                for ev in claim.events:
                    yield format_sse(str(ev["event"]), dict(ev.get("data") or {}))
                yield format_sse(
                    "error",
                    {
                        "code": "PARTIAL_EXECUTION",
                        "message": (
                            claim.error_message
                            or "An action in this turn already succeeded before an error occurred. "
                            "Please check your cart or orders before trying again."
                        ),
                    },
                )

            return StreamingResponse(
                _replay_partial(),
                media_type="text/event-stream",
                headers=rate_headers,
            )

    async def _stream_and_record() -> AsyncIterator[str]:
        recorded: list[dict[str, Any]] = []
        mutated = False
        saw_done = False
        saw_error = False
        error_message: str | None = None

        try:
            async for chunk in stream_chat_turn(
                user=current_user,
                bearer_token=bearer_token,
                thread_id=thread_id,
                message=message,
                request_id=request_id,
                approve=payload.approve,
                ack_high_value=payload.ack_high_value,
                pending_action=payload.pending_action,
                action_id=payload.action_id,
                order_lines=order_lines,
            ):
                parsed = _parse_sse_chunk(chunk)
                if parsed is not None:
                    ev_name, ev_data = parsed
                    if ev_name == "error":
                        saw_error = True
                        error_message = str(ev_data.get("message") or "Agent error.")
                    else:
                        recorded.append({"event": ev_name, "data": ev_data})
                        if is_successful_mutating_tool_event(ev_name, ev_data):
                            mutated = True
                        if ev_name == "done":
                            saw_done = True
                yield chunk
        except Exception as exc:
            saw_error = True
            error_message = str(exc)
            raise
        finally:
            if request_id:
                final_status: Literal["COMPLETED", "FAILED"] = (
                    "COMPLETED" if (saw_done and not saw_error) else "FAILED"
                )
                await asyncio.shield(
                    _persist_idempotency_result(
                        user_id=current_user.id,
                        request_id=request_id,
                        status_val=final_status,
                        events=recorded,
                        mutated=mutated,
                        error_message=error_message,
                    )
                )

    return StreamingResponse(
        _stream_and_record(),
        media_type="text/event-stream",
        headers=rate_headers,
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
