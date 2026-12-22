"""Restaurant open-status (including overnight hours) and dish availability checks."""

from __future__ import annotations

from datetime import time

from app.guardrails.codes import ErrorCode
from app.guardrails.types import DishFacts, RestaurantFacts, Verdict


def is_within_open_hours(open_time: time, close_time: time, local_time: time) -> bool:
    """Return True if local_time falls inside [open_time, close_time), handling overnight wrap."""
    if open_time == close_time:
        return True  # 24-hour window
    if open_time < close_time:
        return open_time <= local_time < close_time
    # Overnight window, e.g. 18:00 - 02:00
    return local_time >= open_time or local_time < close_time


def check_restaurant_open(
    restaurant: RestaurantFacts,
    *,
    enforce_open_hours: bool = False,
    local_time: time | None = None,
) -> Verdict:
    """Reject closed restaurants and, when enabled, restaurants outside open_hours."""
    if not restaurant.is_open:
        return Verdict.deny(
            ErrorCode.RESTAURANT_CLOSED,
            f"Restaurant {restaurant.id} is currently closed.",
            details={"restaurant_id": restaurant.id, "reason": "is_open_false"},
        )

    if (
        enforce_open_hours
        and restaurant.open_time is not None
        and restaurant.close_time is not None
        and local_time is not None
        and not is_within_open_hours(restaurant.open_time, restaurant.close_time, local_time)
    ):
        return Verdict.deny(
            ErrorCode.RESTAURANT_CLOSED,
            f"Restaurant {restaurant.id} is outside operating hours.",
            details={
                "restaurant_id": restaurant.id,
                "reason": "outside_hours",
                "open_time": restaurant.open_time.isoformat(),
                "close_time": restaurant.close_time.isoformat(),
                "local_time": local_time.isoformat(),
            },
        )

    return Verdict.ok()


def check_dish_available(dish: DishFacts) -> Verdict:
    """Reject unavailable dishes."""
    if not dish.available:
        return Verdict.deny(
            ErrorCode.DISH_UNAVAILABLE,
            f"{dish.name} is currently unavailable.",
            details={"dish_id": dish.id},
        )
    return Verdict.ok()
