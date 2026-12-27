"""Unit tests for persisted chat idempotency claim, replay, conflict, and partial-failure rules."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import Any

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError
from app.models import ChatTurnRequest
from app.services.chat_idempotency_service import (
    claim_chat_request,
    compute_request_fingerprint,
    finalize_chat_request,
    is_successful_mutating_tool_event,
)


class _ScalarsResult:
    def __init__(self, row: Any) -> None:
        self._row = row

    def first(self) -> Any:
        return self._row


class _FakeIdempotencySession:
    def __init__(self) -> None:
        self.rows: dict[tuple[uuid.UUID, str], ChatTurnRequest] = {}
        self.pending: ChatTurnRequest | None = None

    @asynccontextmanager
    async def begin_nested(self):
        try:
            yield
        except Exception:
            self.pending = None
            raise

    def add(self, obj: ChatTurnRequest) -> None:
        self.pending = obj

    async def flush(self) -> None:
        if self.pending is not None:
            key = (self.pending.user_id, self.pending.request_id)
            if key in self.rows:
                raise IntegrityError("duplicate", {}, Exception("dup"))
            self.rows[key] = self.pending
            self.pending = None

    async def scalars(self, stmt: Any) -> _ScalarsResult:
        params = stmt.compile().params
        uid = next((v for k, v in params.items() if "user_id" in k), None)
        rid = next((v for k, v in params.items() if "request_id" in k), None)
        return _ScalarsResult(self.rows.get((uid, rid)))  # type: ignore[arg-type]

    async def commit(self) -> None:
        return None


async def test_idempotency_execute_complete_and_replay() -> None:
    session = _FakeIdempotencySession()
    uid = uuid.uuid4()
    fp = compute_request_fingerprint(
        thread_id="t1",
        message="Add masala dosa",
        approve=None,
        ack_high_value=None,
        pending_action=None,
        action_id=None,
    )

    first = await claim_chat_request(
        session, user_id=uid, request_id="req-1", thread_id="t1", fingerprint=fp  # type: ignore[arg-type]
    )
    assert first.outcome == "execute"

    # Concurrent duplicate while IN_PROGRESS raises 409 REQUEST_IN_PROGRESS.
    with pytest.raises(AppError) as busy_err:
        await claim_chat_request(
            session, user_id=uid, request_id="req-1", thread_id="t1", fingerprint=fp  # type: ignore[arg-type]
        )
    assert busy_err.value.code == "REQUEST_IN_PROGRESS"

    # Reusing request_id with a different payload raises 409 IDEMPOTENCY_CONFLICT.
    other_fp = compute_request_fingerprint(
        thread_id="t1",
        message="Different message",
        approve=None,
        ack_high_value=None,
        pending_action=None,
        action_id=None,
    )
    with pytest.raises(AppError) as conflict_err:
        await claim_chat_request(
            session, user_id=uid, request_id="req-1", thread_id="t1", fingerprint=other_fp  # type: ignore[arg-type]
        )
    assert conflict_err.value.code == "IDEMPOTENCY_CONFLICT"

    stored_events = [
        {
            "event": "tool_result",
            "data": {"id": "c1", "name": "add_to_cart", "result": {"item_count": 1}},
        },
        {"event": "text", "data": {"delta": "Added masala dosa!"}},
        {"event": "done", "data": {"thread_id": "t1", "status": "completed"}},
    ]
    await finalize_chat_request(
        session,  # type: ignore[arg-type]
        user_id=uid,
        request_id="req-1",
        status="COMPLETED",
        events=stored_events,
        mutated=True,
    )

    # Retry after dropped response replays original SSE events without re-executing!
    replay = await claim_chat_request(
        session, user_id=uid, request_id="req-1", thread_id="t1", fingerprint=fp  # type: ignore[arg-type]
    )
    assert replay.outcome == "replay_completed"
    assert replay.events == stored_events


async def test_idempotency_failed_before_mutation_retries_but_after_mutation_replays() -> None:
    session = _FakeIdempotencySession()
    uid = uuid.uuid4()
    fp = compute_request_fingerprint(
        thread_id="t1",
        message="Order it",
        approve=None,
        ack_high_value=None,
        pending_action=None,
        action_id=None,
    )

    # Attempt 1 fails BEFORE any mutating tool succeeds -> safe to re-execute.
    await claim_chat_request(
        session, user_id=uid, request_id="req-fail-clean", thread_id="t1", fingerprint=fp  # type: ignore[arg-type]
    )
    await finalize_chat_request(
        session,  # type: ignore[arg-type]
        user_id=uid,
        request_id="req-fail-clean",
        status="FAILED",
        events=[],
        mutated=False,
        error_message="Provider timeout",
    )
    retry = await claim_chat_request(
        session, user_id=uid, request_id="req-fail-clean", thread_id="t1", fingerprint=fp  # type: ignore[arg-type]
    )
    assert retry.outcome == "execute"

    # Attempt 2 fails AFTER add_to_cart succeeded -> NEVER re-executes!
    await claim_chat_request(
        session, user_id=uid, request_id="req-partial", thread_id="t1", fingerprint=fp  # type: ignore[arg-type]
    )
    partial_events = [
        {
            "event": "tool_result",
            "data": {"id": "c1", "name": "add_to_cart", "result": {"item_count": 1}},
        }
    ]
    await finalize_chat_request(
        session,  # type: ignore[arg-type]
        user_id=uid,
        request_id="req-partial",
        status="FAILED",
        events=partial_events,
        mutated=True,
        error_message="Stream failed after add",
    )
    partial_replay = await claim_chat_request(
        session, user_id=uid, request_id="req-partial", thread_id="t1", fingerprint=fp  # type: ignore[arg-type]
    )
    assert partial_replay.outcome == "replay_partial"
    assert partial_replay.events == partial_events


def test_mutating_tool_event_detection() -> None:
    assert (
        is_successful_mutating_tool_event(
            "tool_result", {"name": "add_to_cart", "result": {"item_count": 1}}
        )
        is True
    )
    assert (
        is_successful_mutating_tool_event(
            "tool_result", {"name": "clear_cart", "result": {"item_count": 0}}
        )
        is True
    )
    assert (
        is_successful_mutating_tool_event(
            "tool_result", {"name": "place_order", "result": {"id": "o1"}}
        )
        is True
    )
    assert (
        is_successful_mutating_tool_event(
            "tool_result", {"name": "add_to_cart", "result": {"error": {"code": "X"}}}
        )
        is False
    )
    assert (
        is_successful_mutating_tool_event(
            "tool_result", {"name": "search_restaurants", "result": {}}
        )
        is False
    )
