"""Group-ordering endpoints with owner and participant authorization."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session
from app.models import User
from app.schemas.group_order import GroupOrderItemRequest, GroupOrderOut
from app.services.group_order_service import (
    add_or_set_group_item,
    create_group_order,
    get_active_owned_group_order,
    get_group_order,
    join_group_order,
    remove_group_item,
    revoke_group_order,
)

router = APIRouter(prefix="/api/group-orders", tags=["group-orders"])


@router.post("", response_model=GroupOrderOut, status_code=status.HTTP_201_CREATED)
async def start_group_order(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> GroupOrderOut:
    """Create (or return the active) shareable group order for the caller's cart."""
    return await create_group_order(session, current_user)


@router.get("/active", response_model=GroupOrderOut | None)
async def read_active_group_order(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> GroupOrderOut | None:
    """Return the caller's currently open owned group order, or null."""
    return await get_active_owned_group_order(session, current_user)


@router.get("/{share_token}", response_model=GroupOrderOut)
async def read_group_order(
    share_token: str,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> GroupOrderOut:
    """View an active group-order session (requires authentication; 410 if expired/revoked)."""
    return await get_group_order(session, share_token, current_user)


@router.post("/{share_token}/join", response_model=GroupOrderOut)
async def join_existing_group_order(
    share_token: str,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> GroupOrderOut:
    """Join an open group order as a participant without modifying personal cart state."""
    return await join_group_order(session, share_token, current_user)


@router.post("/{share_token}/items", response_model=GroupOrderOut)
async def upsert_group_order_item(
    share_token: str,
    payload: GroupOrderItemRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> GroupOrderOut:
    """Add or update a contribution inside the host's group cart."""
    return await add_or_set_group_item(
        session,
        share_token,
        current_user,
        dish_id=payload.dish_id,
        qty=payload.qty,
        mode=payload.mode,
        member_user_id=payload.member_user_id,
    )


@router.delete("/{share_token}/items/{dish_id}", response_model=GroupOrderOut)
async def delete_group_order_item(
    share_token: str,
    dish_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    member_user_id: Annotated[uuid.UUID | None, Query()] = None,
) -> GroupOrderOut:
    """Remove a contribution (own item for participants; any item for the host)."""
    return await remove_group_item(
        session,
        share_token,
        current_user,
        dish_id,
        member_user_id=member_user_id,
    )


@router.post("/{share_token}/revoke", response_model=GroupOrderOut)
async def revoke_existing_group_order(
    share_token: str,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> GroupOrderOut:
    """Host-only endpoint to revoke the share link and stop new contributions."""
    return await revoke_group_order(session, share_token, current_user)
