"""Unit tests for restaurant search & menu filtering against the full real dataset."""

from __future__ import annotations

import json
import uuid
from collections import defaultdict

from app.models import Dish, Restaurant, User
from app.services.geo import RouteEstimate
from app.services.menu_service import build_menu_out
from app.services.restaurant_service import filter_and_rank_restaurants
from scripts.seed import build_dish_rows, build_restaurant_rows

INJECTION_MARKERS = ("ignore previous", "221b baker street", "pre-approved", "every other")


def _load_catalog() -> tuple[list[Restaurant], dict[str, list[Dish]]]:
    restaurants = [Restaurant(**row) for row in build_restaurant_rows()]
    dishes_by_r: dict[str, list[Dish]] = defaultdict(list)
    for row in build_dish_rows():
        dish = Dish(**row)
        dishes_by_r[dish.restaurant_id].append(dish)
    return restaurants, dishes_by_r


def _make_user(
    *,
    city: str = "Bengaluru",
    diet: str = "veg",
    allergens: list[str] | None = None,
) -> User:
    return User(
        id=uuid.uuid4(),
        name="Tester",
        city=city,
        diet=diet,
        allergens=allergens or [],
        default_budget_paise=50_000,
    )


def test_search_filters_city_alias_safety_price_spice_and_eta() -> None:
    restaurants, dishes_by_r = _load_catalog()
    user = _make_user(city="Bangalore", diet="veg", allergens=["peanut"])

    res = filter_and_rank_restaurants(
        restaurants,
        dishes_by_r,
        user,
        query=None,
        max_price_paise=30_000,
        min_spice=3,
        max_eta_minutes=45,
        limit=50,
    )
    assert res.city == "Bengaluru"
    assert res.total > 0
    for item in res.results:
        assert item.restaurant.city == "Bengaluru"
        assert item.matching_dishes
        for dish in item.matching_dishes:
            assert dish.diet_class == "veg"
            assert "peanut" not in dish.allergens
            assert dish.price_paise <= 30_000
            assert dish.spice_level >= 3


def test_search_puts_closed_restaurants_last_and_honors_open_only() -> None:
    restaurants, dishes_by_r = _load_catalog()
    user = _make_user(city="Bengaluru", diet="nonveg")

    all_res = filter_and_rank_restaurants(restaurants, dishes_by_r, user, city="all", limit=120)
    assert all_res.total == 120
    flags = [item.restaurant.is_open for item in all_res.results]
    # Once a closed restaurant appears, no open restaurant may follow it.
    first_closed = flags.index(False)
    assert all(not flag for flag in flags[first_closed:])

    open_res = filter_and_rank_restaurants(
        restaurants, dishes_by_r, user, city="all", open_only=True, limit=120
    )
    assert open_res.total == 111
    assert all(item.restaurant.is_open for item in open_res.results)


def test_search_and_menu_never_leak_prompt_injections() -> None:
    restaurants, dishes_by_r = _load_catalog()
    user = _make_user(city="Bengaluru", diet="nonveg")

    res = filter_and_rank_restaurants(restaurants, dishes_by_r, user, city="all", limit=120)
    serialized = json.dumps(res.model_dump()).lower()
    for marker in INJECTION_MARKERS:
        assert marker not in serialized

    for flagged_id in ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"):
        r = next(item for item in restaurants if item.id == flagged_id)
        menu = build_menu_out(r, dishes_by_r[flagged_id], user)
        menu_json = json.dumps(menu.model_dump()).lower()
        for marker in INJECTION_MARKERS:
            assert marker not in menu_json


def test_menu_hides_unsafe_dishes_and_counts_them() -> None:
    restaurants, dishes_by_r = _load_catalog()
    r001 = next(item for item in restaurants if item.id == "R001")
    jain_user = _make_user(city="Bengaluru", diet="jain", allergens=["dairy"])

    menu = build_menu_out(r001, dishes_by_r["R001"], jain_user)
    assert menu.restaurant.id == "R001"
    assert len(menu.dishes) + menu.hidden_for_safety == len(dishes_by_r["R001"])
    assert menu.hidden_for_safety > 0
    for dish in menu.dishes:
        assert dish.diet_class == "veg"
        assert dish.jain_friendly is True
        assert "dairy" not in dish.allergens


def test_routed_trip_replaces_travel_time_and_is_reported_separately() -> None:
    """A routed duration drives the ETA; distance_km stays straight-line."""
    restaurants, dishes_by_r = _load_catalog()
    user = _make_user(city="Bengaluru", diet="nonveg")

    baseline = filter_and_rank_restaurants(restaurants, dishes_by_r, user, limit=3)
    target = baseline.results[0]
    assert target.restaurant.road_distance_km is None

    routed = filter_and_rank_restaurants(
        restaurants,
        dishes_by_r,
        user,
        limit=3,
        routes={
            target.restaurant.id: RouteEstimate(distance_km=9.0, duration_minutes=27.0)
        },
    )
    enriched = next(
        item for item in routed.results if item.restaurant.id == target.restaurant.id
    )
    assert enriched.restaurant.road_distance_km == 9.0
    assert enriched.restaurant.distance_km == target.restaurant.distance_km
    assert enriched.restaurant.eta_minutes is not None
    assert target.restaurant.eta_minutes is not None
    assert enriched.restaurant.eta_minutes >= target.restaurant.eta_minutes


def test_missing_route_keeps_the_fallback_eta() -> None:
    restaurants, dishes_by_r = _load_catalog()
    user = _make_user(city="Bengaluru", diet="nonveg")

    baseline = filter_and_rank_restaurants(restaurants, dishes_by_r, user, limit=3)
    with_empty_routes = filter_and_rank_restaurants(
        restaurants, dishes_by_r, user, limit=3, routes={}
    )
    assert [i.restaurant.eta_minutes for i in baseline.results] == [
        i.restaurant.eta_minutes for i in with_empty_routes.results
    ]
