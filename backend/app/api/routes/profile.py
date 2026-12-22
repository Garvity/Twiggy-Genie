"""User profile routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session
from app.models import User
from app.schemas.profile import ProfileOut, ProfileUpdate
from app.services.profile_service import update_profile

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=ProfileOut)
async def read_profile(
    current_user: Annotated[User, Depends(get_current_user)],
) -> ProfileOut:
    """Return the authenticated user's profile and safety preferences."""
    return ProfileOut.model_validate(current_user)


@router.patch("", response_model=ProfileOut)
async def patch_profile(
    payload: ProfileUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ProfileOut:
    """Partially update the authenticated user's profile."""
    updated = await update_profile(session, current_user, payload)
    return ProfileOut.model_validate(updated)
