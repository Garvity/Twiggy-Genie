"""Restaurant search endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session
from app.models import User
from app.schemas.auth import DietLiteral
from app.schemas.restaurant import (
    DEFAULT_MAX_DISHES_PER_RESTAURANT,
    DEFAULT_SEARCH_LIMIT,
    MAX_DISHES_PER_RESTAURANT,
    MAX_SEARCH_LIMIT,
    DishLookupItem,
    DishLookupRequest,
    RestaurantSearchResponse,
)
from app.services.restaurant_service import lookup_dishes, search_restaurants

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


@router.post("/dishes/lookup", response_model=list[DishLookupItem])
async def lookup_dishes_route(
    payload: DishLookupRequest,
    _current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[DishLookupItem]:
    """Restore dish image URLs and ratings for saved chat suggestions."""
    return await lookup_dishes(session, payload.dish_ids)


@router.get("", response_model=RestaurantSearchResponse)
async def list_restaurants(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    city: str | None = Query(default=None, description="City name/alias, or 'all'"),
    q: str | None = Query(default=None, description="Dish, restaurant, or cuisine query"),
    cuisine: str | None = Query(default=None),
    max_price_paise: int | None = Query(default=None, ge=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, ge=1),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    veg_only: bool = Query(default=False),
    jain_only: bool = Query(default=False),
    open_only: bool = Query(default=False),
    closed_only: bool = Query(default=False),
    diet: Annotated[
        DietLiteral | None,
        Query(
            description="Browse-only diet filter; never updates profile or relaxes allergens.",
        ),
    ] = None,
    limit: int = Query(default=DEFAULT_SEARCH_LIMIT, ge=1, le=MAX_SEARCH_LIMIT),
    offset: int = Query(default=0, ge=0),
    max_dishes_per_restaurant: int = Query(
        default=DEFAULT_MAX_DISHES_PER_RESTAURANT,
        ge=1,
        le=MAX_DISHES_PER_RESTAURANT,
        description="Cap on safe matching dishes returned per restaurant.",
    ),
) -> RestaurantSearchResponse:
    """Search restaurants and matching safe dishes using the user's safety profile."""
    return await search_restaurants(
        session,
        current_user,
        city=city,
        query=q,
        cuisine=cuisine,
        max_price_paise=max_price_paise,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        min_spice=min_spice,
        max_spice=max_spice,
        veg_only=veg_only,
        jain_only=jain_only,
        open_only=open_only,
        closed_only=closed_only,
        diet_filter=diet,
        limit=limit,
        offset=offset,
        max_dishes_per_restaurant=max_dishes_per_restaurant,
    )
