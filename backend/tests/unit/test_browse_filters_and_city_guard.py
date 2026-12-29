"""Unit tests for browse-only filters (open/closed, diet) and cross-city order blocking."""

from __future__ import annotations

import uuid

import pytest

from app.core.errors import AppError
from app.guardrails import ErrorCode
from app.models import Dish, Restaurant, User
from app.services.cart_service import add_or_set_cart_item
from app.services.confirmation_service import create_order_preview
from app.services.order_service import place_order
from app.services.profile_service import require_restaurant_in_user_city
from app.services.restaurant_service import filter_and_rank_restaurants


def _make_restaurant(rid: str, city: str, *, is_open: bool = True) -> Restaurant:
    return Restaurant(
        id=rid,
        name=f"Kitchen {rid}",
        city=city,
        cuisine="North Indian",
        lat=12.97,
        lng=77.59,
        rating=4.3,
        open_hours="10:00-23:00",
        is_open=is_open,
        price_band=2,
        description_raw="",
        description_clean="",
        injection_flagged=False,
    )


def _make_dish(
    did: str,
    rid: str,
    *,
    diet_class: str = "veg",
    jain_friendly: bool = False,
    allergens: list[str] | None = None,
) -> Dish:
    return Dish(
        id=did,
        restaurant_id=rid,
        name=f"Dish {did}",
        base_name=f"Dish {did}",
        variant=None,
        diet_class=diet_class,
        jain_friendly=jain_friendly,
        spice_level=2,
        allergens=allergens or [],
        price_paise=20_000,
        prep_minutes=15,
        rating=4.2,
        available=True,
    )


def _make_user(
    city: str = "Bengaluru",
    diet: str = "veg",
    allergens: list[str] | None = None,
) -> User:
    return User(
        id=uuid.uuid4(),
        name="Diner",
        address=f"Flat 1, MG Road, {city}",
        city=city,
        lat=12.97,
        lng=77.59,
        diet=diet,
        allergens=allergens or [],
        default_budget_paise=50_000,
    )


def test_open_only_and_closed_only_filters() -> None:
    user = _make_user()
    open_r = _make_restaurant("R1", "Bengaluru", is_open=True)
    closed_r = _make_restaurant("R2", "Bengaluru", is_open=False)
    dishes = {"R1": [_make_dish("D1", "R1")], "R2": [_make_dish("D2", "R2")]}

    open_res = filter_and_rank_restaurants([open_r, closed_r], dishes, user, open_only=True)
    assert [r.restaurant.id for r in open_res.results] == ["R1"]

    closed_res = filter_and_rank_restaurants([open_r, closed_r], dishes, user, closed_only=True)
    assert [r.restaurant.id for r in closed_res.results] == ["R2"]


def test_browse_diet_filter_does_not_mutate_profile_or_relax_allergens() -> None:
    user = _make_user(diet="veg", allergens=["peanut"])
    rest = _make_restaurant("R1", "Bengaluru")
    dishes = {
        "R1": [
            _make_dish("D_VEG", "R1", diet_class="veg"),
            _make_dish("D_CHICKEN", "R1", diet_class="nonveg"),
            _make_dish("D_PEANUT", "R1", diet_class="nonveg", allergens=["peanut"]),
        ]
    }

    res = filter_and_rank_restaurants([rest], dishes, user, diet_filter="nonveg")
    ids = {d.id for d in res.results[0].matching_dishes}
    assert ids == {"D_VEG", "D_CHICKEN"}
    assert "D_PEANUT" not in ids
    # Saved profile diet MUST stay untouched.
    assert user.diet == "veg"


def test_cross_city_check_blocks_other_city_and_allows_city_alias() -> None:
    blr_user = _make_user(city="Bangalore")
    blr_rest = _make_restaurant("R1", "Bengaluru")
    mum_rest = _make_restaurant("R2", "Mumbai")

    # Alias match succeeds.
    require_restaurant_in_user_city(blr_user, blr_rest)

    with pytest.raises(AppError) as exc_info:
        require_restaurant_in_user_city(blr_user, mum_rest)
    assert exc_info.value.code == ErrorCode.RESTAURANT_OUT_OF_CITY.value
    assert exc_info.value.status_code == 409
    assert "Mumbai" in exc_info.value.message
    assert "Bengaluru" in exc_info.value.message


async def test_cart_preview_and_place_order_reject_out_of_city_restaurant() -> None:
    class _FakeDb:
        def __init__(self, rest: Restaurant, dish: Dish) -> None:
            self._rest = rest
            self._dish = dish

        async def get(self, model: type[object], pk: str) -> object | None:
            if model is Dish and pk == self._dish.id:
                return self._dish
            if model is Restaurant and pk == self._rest.id:
                return self._rest
            return None

        async def execute(self, _stmt: object) -> object:
            dish, rest = self._dish, self._rest

            class _R:
                def first(self) -> object:
                    return (dish, rest)

            return _R()

        async def scalar(self, _stmt: object) -> object:
            # `count_active_orders` — no active orders in this fixture.
            return 0

        async def scalars(self, _stmt: object) -> object:
            class _S:
                def first(self) -> object:
                    return type(
                        "_Cart",
                        (),
                        {"id": uuid.uuid4(), "restaurant_id": "R_MUM", "items": [object()]},
                    )()

            return _S()

        async def rollback(self) -> None:
            return None

    user = _make_user(city="Bengaluru")
    mum_rest = _make_restaurant("R_MUM", "Mumbai")
    mum_dish = _make_dish("D_MUM", "R_MUM")
    db = _FakeDb(mum_rest, mum_dish)

    with pytest.raises(AppError) as exc1:
        await add_or_set_cart_item(db, user, dish_id="D_MUM", qty=1)  # type: ignore[arg-type]
    assert exc1.value.code == ErrorCode.RESTAURANT_OUT_OF_CITY.value

    with pytest.raises(AppError) as exc2:
        await create_order_preview(db, user)  # type: ignore[arg-type]
    assert exc2.value.code == ErrorCode.RESTAURANT_OUT_OF_CITY.value

    class _PlaceDb(_FakeDb):
        async def execute(self, _stmt: object) -> object:
            class _Row:
                id = uuid.uuid4()
                cart_id = uuid.uuid4()
                cart_hash = "abc"
                total_paise = 20_000
                requires_ack = False

            class _Res:
                def first(self) -> _Row:
                    return _Row()

            return _Res()

    with pytest.raises(AppError) as exc3:
        await place_order(_PlaceDb(mum_rest, mum_dish), user, confirmation_id=uuid.uuid4())  # type: ignore[arg-type]
    assert exc3.value.code == ErrorCode.RESTAURANT_OUT_OF_CITY.value
