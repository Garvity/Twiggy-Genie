"""Restaurant and dish schemas (intentionally omits raw/clean description text)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

# Shared retrieval bounds so REST, MCP, service functions and agent schemas agree.
DEFAULT_SEARCH_LIMIT = 20
MAX_SEARCH_LIMIT = 120
DEFAULT_MAX_DISHES_PER_RESTAURANT = 5
MAX_DISHES_PER_RESTAURANT = 50
DEFAULT_MENU_PAGE_SIZE = 50
MAX_MENU_PAGE_SIZE = 200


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
    # Driving distance from a routing provider; None when routing is unavailable.
    # `distance_km` stays strictly straight-line so the two are never confused.
    road_distance_km: float | None = None
    eta_minutes: int | None = None
    image_url: str | None = None
    image_credit: str | None = None


class RestaurantSearchResult(BaseModel):
    restaurant: RestaurantSummary
    matching_dishes: list[DishOut] = Field(default_factory=list)
    hidden_for_safety: int = 0
    # Total safe dishes matching this restaurant before the per-restaurant dish cap.
    matching_dishes_total: int = 0


class RestaurantSearchResponse(BaseModel):
    city: str | None = None
    total: int
    results: list[RestaurantSearchResult]
    offset: int = 0
    limit: int = DEFAULT_SEARCH_LIMIT
    has_more: bool = False
    next_offset: int | None = None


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
