"""Unit tests for unified retrieval pagination across search and menu results."""

from __future__ import annotations

import uuid
from collections import defaultdict

import pytest
from pydantic import ValidationError

from app.agent.mcp_tools import AGENT_DEFAULT_DISHES_PER_RESTAURANT, _MenuArgs, _SearchArgs
from app.models import Dish, Restaurant, User
from app.schemas.restaurant import (
    DEFAULT_MAX_DISHES_PER_RESTAURANT,
    MAX_DISHES_PER_RESTAURANT,
    MAX_MENU_PAGE_SIZE,
    MAX_SEARCH_LIMIT,
)
from app.services.menu_service import build_menu_out
from app.services.restaurant_service import filter_and_rank_restaurants
from scripts.seed import build_dish_rows, build_restaurant_rows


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


def test_search_pagination_metadata_and_no_duplicates_across_pages() -> None:
    restaurants, dishes_by_r = _load_catalog()
    user = _make_user(diet="nonveg")

    seen_restaurant_ids: list[str] = []
    offset = 0
    page_count = 0
    while True:
        page = filter_and_rank_restaurants(
            restaurants,
            dishes_by_r,
            user,
            city="all",
            limit=20,
            offset=offset,
        )
        assert page.total == 120
        assert page.offset == offset
        assert page.limit == 20
        assert len(page.results) <= 20
        seen_restaurant_ids.extend(item.restaurant.id for item in page.results)
        page_count += 1
        if not page.has_more:
            assert page.next_offset is None
            break
        assert page.next_offset == offset + len(page.results)
        offset = page.next_offset

    assert page_count == 6
    assert len(seen_restaurant_ids) == 120
    assert len(set(seen_restaurant_ids)) == 120


def test_search_default_and_explicit_dish_caps() -> None:
    restaurants, dishes_by_r = _load_catalog()
    user = _make_user(diet="nonveg")

    default_page = filter_and_rank_restaurants(
        restaurants, dishes_by_r, user, city="all", limit=5
    )
    assert DEFAULT_MAX_DISHES_PER_RESTAURANT == 5
    for item in default_page.results:
        assert len(item.matching_dishes) <= 5
        assert item.matching_dishes_total >= len(item.matching_dishes)

    twenty = filter_and_rank_restaurants(
        restaurants, dishes_by_r, user, city="all", limit=3, max_dishes_per_restaurant=20
    )
    assert all(len(item.matching_dishes) <= 20 for item in twenty.results)
    assert max(len(item.matching_dishes) for item in twenty.results) > 5

    uncapped = filter_and_rank_restaurants(
        restaurants,
        dishes_by_r,
        user,
        city="all",
        limit=120,
        max_dishes_per_restaurant=MAX_DISHES_PER_RESTAURANT,
    )
    for item in uncapped.results:
        assert len(item.matching_dishes) == item.matching_dishes_total


@pytest.mark.parametrize("page_size", [7, 20, 49])
def test_every_page_keeps_diet_and_allergen_filtering(page_size: int) -> None:
    restaurants, dishes_by_r = _load_catalog()
    user = _make_user(diet="veg", allergens=["peanut"])

    offset = 0
    pages = 0
    while True:
        page = filter_and_rank_restaurants(
            restaurants,
            dishes_by_r,
            user,
            city="all",
            limit=page_size,
            offset=offset,
            max_dishes_per_restaurant=10,
        )
        for item in page.results:
            for dish in item.matching_dishes:
                assert dish.diet_class == "veg"
                assert "peanut" not in dish.allergens
        pages += 1
        if not page.has_more:
            break
        offset = page.next_offset or 0
        assert pages < 50  # guard against a runaway pagination loop
    assert pages >= 1


def test_offset_past_end_returns_empty_page_without_lying() -> None:
    restaurants, dishes_by_r = _load_catalog()
    user = _make_user(diet="nonveg")

    page = filter_and_rank_restaurants(
        restaurants, dishes_by_r, user, city="all", limit=20, offset=500
    )
    assert page.total == 120
    assert page.results == []
    assert page.has_more is False
    assert page.next_offset is None


def test_menu_default_is_full_menu_and_pagination_is_consistent() -> None:
    restaurants, dishes_by_r = _load_catalog()
    restaurant = next(r for r in restaurants if r.id == "R001")
    user = _make_user(diet="nonveg")

    full = build_menu_out(restaurant, dishes_by_r["R001"], user)
    assert full.limit is None
    assert full.has_more is False
    assert full.total_dishes == len(full.dishes)
    assert full.next_offset is None

    seen_ids: list[str] = []
    offset = 0
    while True:
        page = build_menu_out(
            restaurant, dishes_by_r["R001"], user, limit=3, offset=offset
        )
        assert page.total_dishes == full.total_dishes
        assert page.hidden_for_safety == full.hidden_for_safety
        assert len(page.dishes) <= 3
        seen_ids.extend(d.id for d in page.dishes)
        if not page.has_more:
            assert page.next_offset is None
            break
        assert page.next_offset == offset + len(page.dishes)
        offset = page.next_offset

    assert seen_ids == [d.id for d in full.dishes]
    assert len(set(seen_ids)) == len(seen_ids)


def test_menu_pagination_never_bypasses_safety_filtering() -> None:
    restaurants, dishes_by_r = _load_catalog()
    restaurant = next(r for r in restaurants if r.id == "R001")
    user = _make_user(diet="jain", allergens=["dairy"])

    # Even a single-dish page must contain only safe dishes.
    page = build_menu_out(restaurant, dishes_by_r["R001"], user, limit=1, offset=0)
    for dish in page.dishes:
        assert dish.diet_class == "veg"
        assert dish.jain_friendly is True
        assert "dairy" not in dish.allergens


def test_retrieval_limits_agree_across_rest_mcp_and_agent_schemas() -> None:
    assert MAX_SEARCH_LIMIT == 120

    args = _SearchArgs(limit=MAX_SEARCH_LIMIT)
    assert args.limit == 120
    assert args.offset == 0
    assert args.max_dishes_per_restaurant == AGENT_DEFAULT_DISHES_PER_RESTAURANT == 6

    with pytest.raises(ValidationError):
        _SearchArgs(limit=MAX_SEARCH_LIMIT + 1)
    with pytest.raises(ValidationError):
        _SearchArgs(offset=-1)
    with pytest.raises(ValidationError):
        _SearchArgs(max_dishes_per_restaurant=MAX_DISHES_PER_RESTAURANT + 1)

    menu_args = _MenuArgs(restaurant_id="R001", limit=MAX_MENU_PAGE_SIZE, offset=5)
    assert menu_args.limit == MAX_MENU_PAGE_SIZE
    assert menu_args.offset == 5
    with pytest.raises(ValidationError):
        _MenuArgs(restaurant_id="R001", limit=MAX_MENU_PAGE_SIZE + 1)
