"""Authentication routes (Firebase exchange and user-linked MCP tokens)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session
from app.core.config import settings
from app.core.limiter import limiter
from app.models import User
from app.schemas.auth import FirebaseExchangeRequest, McpTokenResponse, TokenResponse
from app.services.auth_service import create_user_mcp_token, exchange_firebase_token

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


@router.post("/mcp-token", response_model=McpTokenResponse)
@limiter.limit(settings.mcp_token_rate_limit)
async def mint_mcp_token(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
) -> McpTokenResponse:
    """Mint an expiring MCP bearer token bound to the authenticated user's account."""
    token, expires_at, expires_in_seconds = create_user_mcp_token(current_user)
    return McpTokenResponse(
        token=token,
        user_id=current_user.id,
        expires_at=expires_at,
        expires_in_seconds=expires_in_seconds,
    )
