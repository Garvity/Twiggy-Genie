"""Restaurant menu response schema."""

from __future__ import annotations

from pydantic import BaseModel

from app.schemas.restaurant import DishOut, RestaurantSummary


class MenuOut(BaseModel):
    restaurant: RestaurantSummary
    dishes: list[DishOut]
    hidden_for_safety: int = 0
