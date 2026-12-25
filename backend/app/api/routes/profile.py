"""User profile routes."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session
from app.models import User
from app.schemas.address import AddressCreate, AddressOut, AddressUpdate
from app.schemas.profile import ProfileOut, ProfileUpdate
from app.services.address_service import (
    create_address,
    delete_address,
    list_addresses,
    select_address,
    update_address,
)
from app.services.profile_service import build_profile_out, update_profile

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=ProfileOut)
async def read_profile(
    current_user: Annotated[User, Depends(get_current_user)],
) -> ProfileOut:
    """Return the authenticated user's profile and safety preferences."""
    return build_profile_out(current_user)


@router.patch("", response_model=ProfileOut)
async def patch_profile(
    payload: ProfileUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ProfileOut:
    """Partially update the authenticated user's profile."""
    updated = await update_profile(session, current_user, payload)
    return build_profile_out(updated)


@router.get("/addresses", response_model=list[AddressOut])
async def read_addresses(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[AddressOut]:
    """List saved delivery addresses for the authenticated user."""
    return await list_addresses(session, current_user)


@router.post("/addresses", response_model=AddressOut, status_code=status.HTTP_201_CREATED)
async def add_address(
    payload: AddressCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AddressOut:
    """Add a saved delivery address (first address becomes default automatically)."""
    return await create_address(session, current_user, payload)


@router.patch("/addresses/{address_id}", response_model=AddressOut)
async def edit_address(
    address_id: uuid.UUID,
    payload: AddressUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AddressOut:
    """Update one saved delivery address owned by the authenticated user."""
    return await update_address(session, current_user, address_id, payload)


@router.delete("/addresses/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_address(
    address_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Delete a saved delivery address owned by the authenticated user."""
    await delete_address(session, current_user, address_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/addresses/{address_id}/select", response_model=AddressOut)
async def set_default_address(
    address_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AddressOut:
    """Select an address as default and sync it onto the user profile."""
    return await select_address(session, current_user, address_id)
