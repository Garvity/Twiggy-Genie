"""Restaurant and dish schemas (intentionally omits raw/clean description text)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class DishOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    restaurant_id: str
    name: str
    base_name: str
    variant: str | None = None
    diet_class: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price_paise: int
    prep_minutes: int
    rating: float
    available: bool
    image_url: str | None = None
    image_credit: str | None = None


class RestaurantSummary(BaseModel):
    """Factual restaurant card — never exposes untrusted description fields."""

    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: float | None = None
    eta_minutes: int | None = None
    image_url: str | None = None
    image_credit: str | None = None


class RestaurantSearchResult(BaseModel):
    restaurant: RestaurantSummary
    matching_dishes: list[DishOut] = Field(default_factory=list)
    hidden_for_safety: int = 0


class RestaurantSearchResponse(BaseModel):
    city: str | None = None
    total: int
    results: list[RestaurantSearchResult]


class DishLookupRequest(BaseModel):
    dish_ids: list[str] = Field(min_length=1, max_length=60)


class DishLookupItem(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: str
    restaurant_rating: float
    rating: float
    image_url: str | None = None
    available: bool
