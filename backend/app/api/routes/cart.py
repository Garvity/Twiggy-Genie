"""Cart endpoints scoped to the authenticated user."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session
from app.models import User
from app.schemas.cart import CartAddRequest, CartOut
from app.services.cart_service import (
    add_or_set_cart_item,
    clear_cart,
    remove_cart_item,
    view_cart,
)

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("", response_model=CartOut)
async def read_cart(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CartOut:
    """Return the authenticated user's active cart."""
    return await view_cart(session, current_user)


@router.post("/items", response_model=CartOut)
async def add_cart_item(
    payload: CartAddRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CartOut:
    """Add or update a dish in the authenticated user's cart (guardrails enforced)."""
    return await add_or_set_cart_item(
        session,
        current_user,
        dish_id=payload.dish_id,
        qty=payload.qty,
        mode=payload.mode,
        replace_cart=payload.replace_cart,
        thread_id=payload.thread_id,
    )


@router.delete("/items/{dish_id}", response_model=CartOut)
async def delete_cart_item(
    dish_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CartOut:
    """Remove a dish from the authenticated user's cart."""
    return await remove_cart_item(session, current_user, dish_id)


@router.delete("", response_model=CartOut)
async def empty_cart(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CartOut:
    """Abandon/clear the authenticated user's active cart."""
    return await clear_cart(session, current_user)
