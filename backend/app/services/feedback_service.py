"""Service for persisting thumbs up/down feedback on Genie assistant replies."""

from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models import AgentFeedback, ChatSession, User
from app.schemas.chat import ChatFeedbackOut, ChatFeedbackRequest


def session_uuid_for_thread(user_id: uuid.UUID, thread_id: str) -> uuid.UUID:
    """Deterministically map (user_id, thread_id) to a UUID for chat_sessions.id."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f"twiggy:{user_id}:{thread_id}")


async def record_chat_feedback(
    session: AsyncSession,
    user: User,
    payload: ChatFeedbackRequest,
) -> ChatFeedbackOut:
    """Upsert the backing ChatSession row (scoped to user) and save AgentFeedback."""
    thread_id = payload.thread_id.strip()
    message_id = payload.message_id.strip()
    session_id = session_uuid_for_thread(user.id, thread_id)

    result = await session.execute(select(ChatSession).where(ChatSession.id == session_id))
    chat_session = result.scalar_one_or_none()
    if chat_session is not None and chat_session.user_id != user.id:
        raise AppError(
            code="FORBIDDEN",
            message="You cannot submit feedback for another user's conversation.",
            status_code=403,
        )

    if chat_session is None:
        try:
            async with session.begin_nested():
                chat_session = ChatSession(id=session_id, user_id=user.id, messages=[])
                session.add(chat_session)
                await session.flush()
        except IntegrityError:
            # Another concurrent first submission created the deterministic session row.
            retry = await session.execute(
                select(ChatSession).where(ChatSession.id == session_id)
            )
            chat_session = retry.scalar_one_or_none()
            if chat_session is None:
                raise
            if chat_session.user_id != user.id:
                raise AppError(
                    code="FORBIDDEN",
                    message="You cannot submit feedback for another user's conversation.",
                    status_code=403,
                ) from None

    cleaned_reason = payload.reason.strip() if payload.reason else ""
    feedback = AgentFeedback(
        session_id=session_id,
        user_id=user.id,
        message_id=message_id,
        rating=payload.rating,
        reason=cleaned_reason or None,
    )
    session.add(feedback)
    await session.commit()
    await session.refresh(feedback)

    rating_literal: Literal[-1, 1] = 1 if feedback.rating >= 0 else -1
    return ChatFeedbackOut(
        id=feedback.id,
        thread_id=thread_id,
        message_id=feedback.message_id,
        rating=rating_literal,
        reason=feedback.reason,
    )
