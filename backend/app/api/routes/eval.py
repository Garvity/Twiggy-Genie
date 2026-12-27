"""Eval token endpoint matching the automated MCP test contract."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.core.config import settings
from app.core.errors import AppError
from app.core.limiter import limiter
from app.guardrails import ErrorCode, status_for_code
from app.schemas.auth import EvalTokenRequest, EvalTokenResponse
from app.services.auth_service import create_eval_user_and_token

router = APIRouter(prefix="/api/eval", tags=["eval"])


@router.post("/token", response_model=EvalTokenResponse)
@limiter.limit(settings.eval_rate_limit)
async def mint_eval_token(
    request: Request,
    payload: EvalTokenRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> EvalTokenResponse:
    """Create a fresh isolated eval user and return strictly {"token": "..."}."""
    del request
    if not settings.eval_enabled:
        raise AppError(
            ErrorCode.FORBIDDEN,
            "Eval token endpoint is disabled.",
            status_code=status_for_code(ErrorCode.FORBIDDEN),
        )
    token, _user = await create_eval_user_and_token(session, payload)
    return EvalTokenResponse(token=token)
