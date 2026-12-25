"""Unit tests for Genie chat feedback persistence and auth enforcement."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.errors import AppError
from app.main import app
from app.models import AgentFeedback, ChatSession, User
from app.schemas.chat import ChatFeedbackRequest
from app.services.feedback_service import record_chat_feedback, session_uuid_for_thread


class _StubResult:
    def __init__(self, obj: Any) -> None:
        self._obj = obj

    def scalar_one_or_none(self) -> Any:
        return self._obj


class _FakeFeedbackSession:
    def __init__(self, existing_session: ChatSession | None = None) -> None:
        self.chat_sessions: dict[uuid.UUID, ChatSession] = {}
        if existing_session is not None:
            self.chat_sessions[existing_session.id] = existing_session
        self.feedbacks: list[AgentFeedback] = []
        self.flushed = False
        self.committed = False

    async def execute(self, _stmt: Any) -> _StubResult:
        # Return first session matching deterministic id lookup used in service.
        existing = next(iter(self.chat_sessions.values()), None)
        return _StubResult(existing)

    def add(self, obj: Any) -> None:
        if isinstance(obj, ChatSession):
            self.chat_sessions[obj.id] = obj
        elif isinstance(obj, AgentFeedback):
            self.feedbacks.append(obj)

    async def flush(self) -> None:
        self.flushed = True

    async def commit(self) -> None:
        self.committed = True

    async def refresh(self, obj: Any) -> None:
        if isinstance(obj, AgentFeedback) and obj.id is None:
            obj.id = len(self.feedbacks)

    @asynccontextmanager
    async def begin_nested(self) -> Any:
        yield


def _make_user() -> User:
    return User(
        id=uuid.uuid4(),
        name="Diner",
        city="Bengaluru",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )


async def test_record_chat_feedback_upserts_session_and_persists_reason() -> None:
    user = _make_user()
    fake_db = _FakeFeedbackSession()
    req = ChatFeedbackRequest(
        thread_id="t-123",
        message_id="asst-1",
        rating=1,
        reason="  Super helpful spice suggestions!  ",
    )

    out = await record_chat_feedback(fake_db, user, req)  # type: ignore[arg-type]

    assert fake_db.flushed is True
    assert fake_db.committed is True
    assert len(fake_db.chat_sessions) == 1
    assert out.id == 1
    assert out.thread_id == "t-123"
    assert out.message_id == "asst-1"
    assert out.rating == 1
    assert out.reason == "Super helpful spice suggestions!"


async def test_record_chat_feedback_handles_empty_optional_reason() -> None:
    user = _make_user()
    fake_db = _FakeFeedbackSession()
    req = ChatFeedbackRequest(
        thread_id="t-456",
        message_id="asst-2",
        rating=-1,
        reason="   ",
    )

    out = await record_chat_feedback(fake_db, user, req)  # type: ignore[arg-type]

    assert out.rating == -1
    assert out.reason is None


async def test_record_chat_feedback_blocks_other_users_session() -> None:
    user_a = _make_user()
    user_b = _make_user()
    sid = session_uuid_for_thread(user_a.id, "t-private")
    existing = ChatSession(id=sid, user_id=user_a.id, messages=[])
    fake_db = _FakeFeedbackSession(existing_session=existing)

    with pytest.raises(AppError) as exc_info:
        await record_chat_feedback(
            fake_db,  # type: ignore[arg-type]
            user_b,
            ChatFeedbackRequest(thread_id="t-private", message_id="m1", rating=1),
        )

    assert exc_info.value.status_code == 403
    assert exc_info.value.code == "FORBIDDEN"


def test_feedback_endpoint_requires_auth() -> None:
    client = TestClient(app)
    res = client.post(
        "/api/chat/feedback",
        json={"thread_id": "t-1", "message_id": "m-1", "rating": 1},
    )
    assert res.status_code == 401
