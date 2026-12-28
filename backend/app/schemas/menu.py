"""Restaurant menu response schema."""

from __future__ import annotations

from pydantic import BaseModel

from app.schemas.restaurant import DishOut, RestaurantSummary


class MenuOut(BaseModel):
    restaurant: RestaurantSummary
    dishes: list[DishOut]
    hidden_for_safety: int = 0
    # Total safe dishes for this restaurant (independent of pagination).
    total_dishes: int = 0
    offset: int = 0
    limit: int | None = None
    has_more: bool = False
    next_offset: int | None = None
