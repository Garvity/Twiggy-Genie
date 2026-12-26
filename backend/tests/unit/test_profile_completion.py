"""Unit tests for profile completion enforcement, any diet, custom allergens, and spice 0-5."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import stream_chat_turn
from app.core.errors import AppError
from app.guardrails import DishFacts, ErrorCode, UserFacts, check_allergens, check_diet
from app.models import Dish, Restaurant, User
from app.services.auth_service import exchange_firebase_token
from app.services.cart_service import add_or_set_cart_item
from app.services.confirmation_service import create_order_preview
from app.services.menu_service import get_restaurant_menu
from app.services.order_service import place_order
from app.services.profile_service import is_profile_complete, missing_profile_fields
from app.services.restaurant_service import filter_and_rank_restaurants, search_restaurants


class _EmptyScalars:
    def first(self) -> Any | None:
        return None


class _FakeAuthSession:
    def __init__(self) -> None:
        self.added: list[User] = []

    async def scalars(self, _stmt: Any) -> _EmptyScalars:
        return _EmptyScalars()

    def add(self, obj: User) -> None:
        self.added.append(obj)

    async def commit(self) -> None:
        return None

    async def refresh(self, obj: User) -> None:
        if obj.id is None:
            obj.id = uuid.uuid4()


def _incomplete_user() -> User:
    return User(
        id=uuid.uuid4(),
        name="New User",
        address=None,
        city="",
        lat=None,
        lng=None,
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )


async def test_new_firebase_user_defaults_address_and_city_to_empty() -> None:
    session = _FakeAuthSession()

    def _verifier(_token: str) -> dict[str, Any]:
        return {"uid": "fb-new-1", "email": "new@example.com", "name": "Ananya"}

    _tok, user, is_new = await exchange_firebase_token(
        session,  # type: ignore[arg-type]
        "valid-token",
        verifier=_verifier,
    )

    assert is_new is True
    assert user.address is None
    assert user.city == ""
    assert user.lat is None
    assert user.lng is None
    assert is_profile_complete(user) is False
    assert missing_profile_fields(user) == ["city", "address"]


async def test_incomplete_profile_blocked_across_services_and_agent() -> None:
    user = _incomplete_user()

    for coro in (
        search_restaurants(None, user),  # type: ignore[arg-type]
        get_restaurant_menu(None, user, "R001"),  # type: ignore[arg-type]
        add_or_set_cart_item(None, user, dish_id="D0001", qty=1),  # type: ignore[arg-type]
        create_order_preview(None, user),  # type: ignore[arg-type]
        place_order(None, user, confirmation_id=uuid.uuid4()),  # type: ignore[arg-type]
    ):
        with pytest.raises(AppError) as exc_info:
            await coro
        assert exc_info.value.code == ErrorCode.PROFILE_INCOMPLETE.value
        assert exc_info.value.status_code == 403
        assert "address" in exc_info.value.details["missing_fields"]

    # Genie chat must refuse before calling the model.
    class _NeverCallModel:
        def bind_tools(self, _tools: list[Any]) -> _NeverCallModel:
            return self

        async def ainvoke(self, _messages: list[Any]) -> Any:
            raise AssertionError("LLM must not be invoked when profile is incomplete")

    raw = [
        ev
        async for ev in stream_chat_turn(
            user=user,
            bearer_token="tok",
            thread_id="thread-incomplete",
            message="Recommend spicy paneer nearby and add it to my cart",
            model=_NeverCallModel(),
            tools=[],
            checkpointer=InMemorySaver(),
        )
    ]
    text_events = [
        json.loads(line[5:].strip())["delta"]
        for chunk in raw
        for line in chunk.strip().splitlines()
        if line.startswith("data:") and "delta" in line
    ]
    combined = " ".join(text_events).lower()
    assert "complete your profile" in combined
    assert "address" in combined


def test_missing_address_blocks_profile_completion() -> None:
    user = User(
        id=uuid.uuid4(),
        name="Diner",
        address=None,
        city="Bengaluru",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )
    assert is_profile_complete(user) is False
    assert missing_profile_fields(user) == ["address"]


def test_any_diet_allows_all_classes_while_preserving_allergen_blocks() -> None:
    user = UserFacts(diet="any", allergens=("peanut", "sesame"), default_budget_paise=50_000)

    for dish_class in ("veg", "egg", "nonveg"):
        dish = DishFacts(
            id="D1",
            name="Test Dish",
            diet_class=dish_class,
            jain_friendly=False,
            allergens=(),
            price_paise=20_000,
            available=True,
        )
        assert check_diet(user, dish).allowed is True
        assert check_allergens(user, dish).allowed is True

    # Explicit custom allergen ("sesame") and canonical allergen ("peanut") stay blocked.
    sesame_dish = DishFacts(
        id="D2",
        name="Sesame Noodles",
        diet_class="veg",
        jain_friendly=False,
        allergens=("sesame",),
        price_paise=20_000,
        available=True,
    )
    peanut_dish = DishFacts(
        id="D3",
        name="Chicken Satay",
        diet_class="nonveg",
        jain_friendly=False,
        allergens=("peanut",),
        price_paise=25_000,
        available=True,
    )
    assert check_allergens(user, sesame_dish).allowed is False
    assert check_allergens(user, peanut_dish).allowed is False


def test_exact_spice_level_zero_to_five_filtering() -> None:
    user = User(
        id=uuid.uuid4(),
        name="Diner",
        address="12th Main, Indiranagar, Bengaluru",
        city="Bengaluru",
        lat=12.968,
        lng=77.587,
        diet="any",
        allergens=[],
        default_budget_paise=50_000,
    )
    rest = Restaurant(
        id="R001",
        name="Spice Lab",
        city="Bengaluru",
        cuisine="North Indian",
        lat=12.968,
        lng=77.587,
        rating=4.4,
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
        description_raw="",
        description_clean="",
        injection_flagged=False,
    )
    dishes = [
        Dish(
            id=f"D00{lvl}",
            restaurant_id="R001",
            name=f"Dish Level {lvl}",
            base_name=f"Dish Level {lvl}",
            variant=None,
            diet_class="veg",
            jain_friendly=False,
            spice_level=lvl,
            allergens=[],
            price_paise=20_000,
            prep_minutes=15,
            rating=4.2,
            available=True,
        )
        for lvl in range(6)
    ]

    for target in range(6):
        res = filter_and_rank_restaurants(
            [rest],
            {"R001": dishes},
            user,
            min_spice=target,
            max_spice=target,
        )
        matched = [d.spice_level for r in res.results for d in r.matching_dishes]
        assert matched == [target]
