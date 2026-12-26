"""Persisted idempotency store for chat turn requests and SSE event replay."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models import ChatTurnRequest

MUTATING_TOOLS: frozenset[str] = frozenset(
    {"add_to_cart", "clear_cart", "place_order", "cancel_order"}
)


def compute_request_fingerprint(
    *,
    thread_id: str,
    message: str | None,
    approve: bool | None,
    ack_high_value: bool | None,
    pending_action: str | None,
    action_id: str | None,
) -> str:
    """Compute a stable SHA-256 fingerprint for a chat request payload."""
    canonical = {
        "thread_id": thread_id,
        "message": (message or "").strip() if message is not None else None,
        "approve": approve,
        "ack_high_value": ack_high_value,
        "pending_action": pending_action,
        "action_id": action_id,
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True, slots=True)
class ClaimResult:
    outcome: Literal["execute", "replay_completed", "replay_partial"]
    events: list[dict[str, Any]]
    error_message: str | None = None


async def claim_chat_request(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    request_id: str,
    thread_id: str,
    fingerprint: str,
) -> ClaimResult:
    """Atomically claim or inspect a (user_id, request_id) chat execution record.

    - New row -> execute turn.
    - Existing COMPLETED row -> replay stored SSE events (zero re-execution).
    - Existing IN_PROGRESS row -> raise 409 REQUEST_IN_PROGRESS.
    - Existing FAILED row with mutated=True -> replay recorded events without re-running tools.
    - Existing FAILED row with mutated=False -> safe to re-execute; reset to IN_PROGRESS.
    """
    row = ChatTurnRequest(
        user_id=user_id,
        request_id=request_id,
        thread_id=thread_id,
        request_fingerprint=fingerprint,
        status="IN_PROGRESS",
        events=[],
        mutated=False,
        error_message=None,
    )
    try:
        async with session.begin_nested():
            session.add(row)
            await session.flush()
        await session.commit()
        return ClaimResult(outcome="execute", events=[])
    except IntegrityError:
        pass

    existing = (
        await session.scalars(
            select(ChatTurnRequest)
            .where(
                ChatTurnRequest.user_id == user_id,
                ChatTurnRequest.request_id == request_id,
            )
            .with_for_update()
        )
    ).first()
    if existing is None:
        raise AppError(
            "REQUEST_IN_PROGRESS",
            "This message is already being processed. Please wait a moment.",
            status_code=409,
        )

    if existing.request_fingerprint != fingerprint:
        raise AppError(
            "IDEMPOTENCY_CONFLICT",
            "This request ID was already used for a different message.",
            status_code=409,
        )

    if existing.status == "COMPLETED":
        return ClaimResult(
            outcome="replay_completed",
            events=list(existing.events or []),
        )

    if existing.status == "IN_PROGRESS":
        raise AppError(
            "REQUEST_IN_PROGRESS",
            "This message is already being processed. Please wait a moment.",
            status_code=409,
        )

    # FAILED
    if existing.mutated:
        return ClaimResult(
            outcome="replay_partial",
            events=list(existing.events or []),
            error_message=existing.error_message,
        )

    # Safe retry: no mutating tool succeeded in the failed attempt.
    existing.status = "IN_PROGRESS"
    existing.events = []
    existing.error_message = None
    await session.commit()
    return ClaimResult(outcome="execute", events=[])


async def finalize_chat_request(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    request_id: str,
    status: Literal["COMPLETED", "FAILED"],
    events: list[dict[str, Any]],
    mutated: bool,
    error_message: str | None = None,
) -> None:
    """Persist terminal execution status, recorded SSE events, and mutation flag."""
    row = (
        await session.scalars(
            select(ChatTurnRequest)
            .where(
                ChatTurnRequest.user_id == user_id,
                ChatTurnRequest.request_id == request_id,
            )
            .with_for_update()
        )
    ).first()
    if row is None:
        return
    row.status = status
    row.events = list(events)
    row.mutated = bool(row.mutated or mutated)
    row.error_message = error_message
    await session.commit()


def is_successful_mutating_tool_event(event_name: str, data: dict[str, Any]) -> bool:
    """Return True when a tool_result event reflects a completed state-changing tool call."""
    if event_name != "tool_result":
        return False
    tool_name = str(data.get("name") or "")
    if tool_name not in MUTATING_TOOLS:
        return False
    result = data.get("result")
    if isinstance(result, dict) and "error" in result:
        return False
    return True
