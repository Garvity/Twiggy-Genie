"""FastAPI dependencies shared across REST routes (user_from_token reused by /mcp)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import AsyncSessionLocal
from app.core.errors import AppError
from app.core.security import TokenKind, decode_access_token
from app.core.telemetry import set_request_user_context
from app.guardrails import ErrorCode, status_for_code
from app.models import User

bearer_scheme = HTTPBearer(auto_error=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Yield a request-scoped AsyncSession."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def user_from_token(
    session: AsyncSession,
    token: str,
    *,
    allowed_kinds: tuple[TokenKind, ...] = ("user",),
) -> User:
    """Decode a backend JWT, enforce token kind, and load the User (shared with /mcp)."""
    payload = decode_access_token(token)
    if payload.kind not in allowed_kinds:
        raise AppError(
            ErrorCode.UNAUTHORIZED,
            "Token type is not permitted for this endpoint.",
            status_code=status_for_code(ErrorCode.UNAUTHORIZED),
        )
    user = await session.get(User, payload.user_id)
    if user is None:
        raise AppError(
            ErrorCode.UNAUTHORIZED,
            "User associated with token was not found.",
            status_code=status_for_code(ErrorCode.UNAUTHORIZED),
        )
    set_request_user_context(user.id, token_kind=payload.kind)
    return user


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> User:
    """Require a valid Authorization: Bearer <jwt> header and return the User."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError(
            ErrorCode.UNAUTHORIZED,
            "Missing bearer token.",
            status_code=status_for_code(ErrorCode.UNAUTHORIZED),
        )
    return await user_from_token(session, credentials.credentials)
