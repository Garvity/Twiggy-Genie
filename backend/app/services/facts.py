"""Adapters converting ORM rows into pure guardrail dataclasses plus local clock."""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.guardrails import DishFacts, RestaurantFacts, UserFacts
from app.models import Dish, Restaurant, User


def user_to_facts(user: User) -> UserFacts:
    return UserFacts(
        diet=user.diet,
        allergens=tuple(user.allergens or ()),
        default_budget_paise=user.default_budget_paise,
    )


def dish_to_facts(dish: Dish) -> DishFacts:
    return DishFacts(
        id=dish.id,
        name=dish.name,
        diet_class=dish.diet_class,
        jain_friendly=dish.jain_friendly,
        allergens=tuple(dish.allergens or ()),
        price_paise=dish.price_paise,
        available=dish.available,
    )


def restaurant_to_facts(restaurant: Restaurant) -> RestaurantFacts:
    return RestaurantFacts(
        id=restaurant.id,
        is_open=restaurant.is_open,
        open_time=restaurant.open_time,
        close_time=restaurant.close_time,
    )


def current_local_time(tz_name: str | None = None) -> time:
    """Return the current wall-clock time in the configured timezone (default IST)."""
    tz = ZoneInfo(tz_name or settings.default_tz)
    return datetime.now(tz=tz).time()
