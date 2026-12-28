"""Menu retrieval service with guardrail filtering and safety counts."""

from __future__ import annotations

from datetime import time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.core.redis import cache_get_json, cache_set_json
from app.guardrails import ErrorCode, check_restaurant_open, dish_safety_verdict, status_for_code
from app.models import Dish, Restaurant, User
from app.schemas.menu import MenuOut
from app.schemas.restaurant import MAX_MENU_PAGE_SIZE, DishOut
from app.services.facts import current_local_time, dish_to_facts, restaurant_to_facts, user_to_facts
from app.services.geo import resolve_user_coords
from app.services.mapping_service import road_distance_km
from app.services.profile_service import require_complete_profile
from app.services.restaurant_service import build_restaurant_summary


def build_menu_out(
    restaurant: Restaurant,
    dishes: list[Dish],
    user: User,
    *,
    include_unavailable: bool = False,
    limit: int | None = None,
    offset: int = 0,
    road_distance_km_value: float | None = None,
) -> MenuOut:
    """Filter unsafe dishes out of a restaurant menu and count hidden_for_safety.

    When `limit` is None the full safety-filtered menu is returned (existing behaviour for
    restaurant detail pages). When `limit` is given, `offset`/`limit` page over the already
    safety-filtered list, so pagination can never bypass diet or allergen filtering.
    """
    user_facts = user_to_facts(user)
    local_t = current_local_time() if settings.enforce_open_hours else None

    safe_dishes: list[DishOut] = []
    hidden_for_safety = 0
    min_safe_prep: int | None = None

    ordered = sorted(dishes, key=lambda d: (d.base_name.lower(), d.price_paise, d.id))
    for dish in ordered:
        if not include_unavailable and not dish.available:
            continue

        verdict = dish_safety_verdict(
            user_facts,
            dish_to_facts(dish),
            restaurant=None,
            check_availability=False,
        )
        if not verdict.allowed:
            hidden_for_safety += 1
            continue

        if min_safe_prep is None or dish.prep_minutes < min_safe_prep:
            min_safe_prep = dish.prep_minutes
        safe_dishes.append(DishOut.model_validate(dish))

    summary = build_restaurant_summary(
        restaurant,
        user,
        prep_minutes=min_safe_prep if min_safe_prep is not None else 15,
        road_distance_km=road_distance_km_value,
    )
    summary.is_open = check_restaurant_open(
        restaurant_to_facts(restaurant),
        enforce_open_hours=settings.enforce_open_hours,
        local_time=local_t,
    ).allowed

    total_dishes = len(safe_dishes)
    safe_offset = max(0, int(offset))
    if limit is None:
        page = safe_dishes[safe_offset:]
        page_limit: int | None = None
    else:
        page_limit = max(1, min(int(limit), MAX_MENU_PAGE_SIZE))
        page = safe_dishes[safe_offset : safe_offset + page_limit]
    next_offset = safe_offset + len(page)
    has_more = next_offset < total_dishes

    return MenuOut(
        restaurant=summary,
        dishes=page,
        hidden_for_safety=hidden_for_safety,
        total_dishes=total_dishes,
        offset=safe_offset,
        limit=page_limit,
        has_more=has_more,
        next_offset=next_offset if has_more else None,
    )


def _serialize_restaurant(r: Restaurant) -> dict:
    return {
        "id": r.id,
        "name": r.name,
        "city": r.city,
        "cuisine": r.cuisine,
        "lat": r.lat,
        "lng": r.lng,
        "rating": r.rating,
        "open_hours": r.open_hours,
        "open_time": r.open_time.isoformat() if r.open_time else None,
        "close_time": r.close_time.isoformat() if r.close_time else None,
        "is_open": r.is_open,
        "price_band": r.price_band,
        "image_url": r.image_url,
        "image_credit": r.image_credit,
        "description_raw": "",
        "description_clean": "",
        "injection_flagged": False,
    }


def _serialize_dish(d: Dish) -> dict:
    return {
        "id": d.id,
        "restaurant_id": d.restaurant_id,
        "name": d.name,
        "base_name": d.base_name,
        "variant": d.variant,
        "diet_class": d.diet_class,
        "jain_friendly": d.jain_friendly,
        "spice_level": d.spice_level,
        "allergens": list(d.allergens or []),
        "price_paise": d.price_paise,
        "prep_minutes": d.prep_minutes,
        "rating": d.rating,
        "available": d.available,
        "image_url": d.image_url,
        "image_credit": d.image_credit,
    }


async def get_restaurant_menu(
    session: AsyncSession,
    user: User,
    restaurant_id: str,
    *,
    include_unavailable: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> MenuOut:
    """Fetch a restaurant and its safety-filtered menu (catalog cached in Redis; safety live)."""
    require_complete_profile(user)
    normalized_id = restaurant_id.strip().upper()
    cache_key = f"twiggy:menu_catalog:{normalized_id}"

    cached = await cache_get_json(cache_key)
    if (
        isinstance(cached, dict)
        and isinstance(cached.get("restaurant"), dict)
        and isinstance(cached.get("dishes"), list)
    ):
        rest_data = dict(cached["restaurant"])
        for t_field in ("open_time", "close_time"):
            raw_t = rest_data.get(t_field)
            if isinstance(raw_t, str):
                rest_data[t_field] = time.fromisoformat(raw_t)
        restaurant = Restaurant(**rest_data)
        dishes = [Dish(**item) for item in cached["dishes"]]
    else:
        fetched = await session.get(Restaurant, normalized_id)
        if fetched is None:
            raise AppError(
                ErrorCode.NOT_FOUND,
                f"Restaurant '{restaurant_id}' was not found.",
                status_code=status_for_code(ErrorCode.NOT_FOUND),
            )
        restaurant = fetched
        dishes = list(
            (await session.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id))).all()
        )
        await cache_set_json(
            cache_key,
            {
                "restaurant": _serialize_restaurant(restaurant),
                "dishes": [_serialize_dish(d) for d in dishes],
            },
        )

    coords = resolve_user_coords(lat=user.lat, lng=user.lng, city=user.city)
    routed_km: float | None = None
    if coords is not None:
        routed_km = await road_distance_km(
            from_lat=coords[0],
            from_lng=coords[1],
            to_lat=restaurant.lat,
            to_lng=restaurant.lng,
        )
    return build_menu_out(
        restaurant,
        dishes,
        user,
        include_unavailable=include_unavailable,
        limit=limit,
        offset=offset,
        road_distance_km_value=routed_km,
    )
