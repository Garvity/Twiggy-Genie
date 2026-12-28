"""Restaurant menu endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session
from app.models import User
from app.schemas.menu import MenuOut
from app.schemas.restaurant import MAX_MENU_PAGE_SIZE
from app.services.menu_service import get_restaurant_menu

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


@router.get("/{restaurant_id}/menu", response_model=MenuOut)
async def read_restaurant_menu(
    restaurant_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    include_unavailable: bool = Query(default=False),
    limit: int | None = Query(
        default=None,
        ge=1,
        le=MAX_MENU_PAGE_SIZE,
        description="Optional page size; omit for the full menu.",
    ),
    offset: int = Query(default=0, ge=0),
) -> MenuOut:
    """Return a restaurant's menu with unsafe dishes filtered and counted."""
    return await get_restaurant_menu(
        session,
        current_user,
        restaurant_id,
        include_unavailable=include_unavailable,
        limit=limit,
        offset=offset,
    )
