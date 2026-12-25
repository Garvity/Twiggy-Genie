"""Menu retrieval service with guardrail filtering and safety counts."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.guardrails import ErrorCode, check_restaurant_open, dish_safety_verdict, status_for_code
from app.models import Dish, Restaurant, User
from app.schemas.menu import MenuOut
from app.schemas.restaurant import DishOut
from app.services.facts import current_local_time, dish_to_facts, restaurant_to_facts, user_to_facts
from app.services.profile_service import require_complete_profile
from app.services.restaurant_service import build_restaurant_summary


def build_menu_out(
    restaurant: Restaurant,
    dishes: list[Dish],
    user: User,
    *,
    include_unavailable: bool = False,
) -> MenuOut:
    """Filter unsafe dishes out of a restaurant menu and count hidden_for_safety."""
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
    )
    summary.is_open = check_restaurant_open(
        restaurant_to_facts(restaurant),
        enforce_open_hours=settings.enforce_open_hours,
        local_time=local_t,
    ).allowed

    return MenuOut(
        restaurant=summary,
        dishes=safe_dishes,
        hidden_for_safety=hidden_for_safety,
    )


async def get_restaurant_menu(
    session: AsyncSession,
    user: User,
    restaurant_id: str,
    *,
    include_unavailable: bool = False,
) -> MenuOut:
    """Fetch a restaurant and its safety-filtered menu."""
    require_complete_profile(user)
    normalized_id = restaurant_id.strip().upper()
    restaurant = await session.get(Restaurant, normalized_id)
    if restaurant is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            f"Restaurant '{restaurant_id}' was not found.",
            status_code=status_for_code(ErrorCode.NOT_FOUND),
        )

    dishes = list(
        (await session.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id))).all()
    )
    return build_menu_out(
        restaurant,
        dishes,
        user,
        include_unavailable=include_unavailable,
    )
