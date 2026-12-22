"""Authentication routes (Firebase ID token -> backend HS256 JWT)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.core.limiter import limiter
from app.schemas.auth import FirebaseExchangeRequest, TokenResponse
from app.services.auth_service import exchange_firebase_token

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/firebase", response_model=TokenResponse)
@limiter.limit("30/minute")
async def firebase_auth(
    request: Request,
    payload: FirebaseExchangeRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TokenResponse:
    """Exchange a verified Firebase ID token for a backend bearer JWT."""
    token, user, is_new_user = await exchange_firebase_token(session, payload.id_token)
    return TokenResponse(token=token, user_id=user.id, is_new_user=is_new_user)
