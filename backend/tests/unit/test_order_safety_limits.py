"""Regression tests for budget vs high-value threshold and max quantity per item (15)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.agent.prompts import build_system_message
from app.core.config import settings
from app.core.errors import AppError
from app.guardrails import ErrorCode, check_high_value_ack, exceeds_default_budget
from app.models import Cart, CartItem, CartStatus, Dish, OrderConfirmation, Restaurant, User
from app.services.cart_service import add_or_set_cart_item, build_cart_out
from app.services.confirmation_service import (
    address_snapshot_for_user,
    compute_cart_hash,
    create_order_preview,
)
from app.services.order_service import place_order


def _make_user(*, budget_paise: int = 40_000) -> User:
    return User(
        id=uuid.uuid4(),
        name="Safety Test User",
        city="Pune",
        address="12 MG Road, Pune",
        lat=18.5204,
        lng=73.8567,
        diet="veg",
        allergens=[],
        default_budget_paise=budget_paise,
    )


def _make_restaurant(rid: str = "R010") -> Restaurant:
    return Restaurant(
        id=rid,
        name="Pune Spice Kitchen",
        city="Pune",
        cuisine="North Indian",
        lat=18.521,
        lng=73.857,
        rating=4.5,
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
        description_raw="",
        description_clean="",
        injection_flagged=False,
    )


def _make_dish(did: str, *, rid: str = "R010", price_paise: int = 20_000) -> Dish:
    return Dish(
        id=did,
        restaurant_id=rid,
        name=f"Paneer Dish {did}",
        base_name=f"Paneer Dish {did}",
        variant="Regular",
        diet_class="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=[],
        price_paise=price_paise,
        prep_minutes=15,
        rating=4.3,
        available=True,
    )


class _FakeResult:
    def __init__(self, items: list[object]) -> None:
        self._items = items

    def first(self) -> object | None:
        return self._items[0] if self._items else None

    def all(self) -> list[object]:
        return list(self._items)

    def one_or_none(self) -> tuple[object, object] | None:
        if len(self._items) == 1 and isinstance(self._items[0], tuple):
            return self._items[0]
        return None


class _FakeSession:
    def __init__(
        self,
        *,
        dishes: dict[str, Dish],
        restaurants: dict[str, Restaurant],
        active_cart: Cart | None = None,
        confirmation: OrderConfirmation | None = None,
        active_orders: int = 0,
    ) -> None:
        self.dishes = dishes
        self.restaurants = restaurants
        self.active_cart = active_cart
        self.confirmation = confirmation
        self.active_orders = active_orders
        self.added: list[object] = []
        self.committed = False
        self.rolled_back = False

    async def get(self, model: type[object], pk: object) -> object | None:
        if model is Dish:
            return self.dishes.get(str(pk))
        if model is Restaurant:
            return self.restaurants.get(str(pk))
        return None

    async def execute(self, stmt: object) -> _FakeResult:
        sql = str(stmt)
        if "FROM dishes JOIN restaurants" in sql:
            for d in self.dishes.values():
                r = self.restaurants.get(d.restaurant_id)
                if r is not None and d.id in sql:
                    return _FakeResult([(d, r)])
            # Fallback to first dish/restaurant when parameterised query hides literal id.
            first_d = next(iter(self.dishes.values()))
            return _FakeResult([(first_d, self.restaurants[first_d.restaurant_id])])
        if "UPDATE order_confirmations" in sql and self.confirmation is not None:
            c = self.confirmation
            return _FakeResult(
                [SimpleNamespace(
                    id=c.id,
                    cart_id=c.cart_id,
                    cart_hash=c.cart_hash,
                    total_paise=c.total_paise,
                    requires_ack=c.requires_ack,
                )]
            )
        return _FakeResult([])

    async def scalar(self, stmt: object) -> object:
        # `count_active_orders` — configurable per fixture.
        return self.active_orders

    async def scalars(self, stmt: object) -> _FakeResult:
        sql = str(stmt)
        if "FROM carts" in sql:
            return _FakeResult([self.active_cart] if self.active_cart else [])
        if "FROM dishes" in sql:
            return _FakeResult(list(self.dishes.values()))
        if "FROM orders" in sql:
            return _FakeResult([])
        if "FROM order_confirmations" in sql:
            return _FakeResult([self.confirmation] if self.confirmation else [])
        return _FakeResult([])

    def add(self, obj: object) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        return

    async def commit(self) -> None:
        self.committed = True

    async def rollback(self) -> None:
        self.rolled_back = True

    async def refresh(self, obj: object) -> None:
        return


def test_app_settings_not_exposed_on_user_model() -> None:
    cols = {c.name for c in User.__table__.columns}
    assert "high_value_paise" not in cols
    assert "max_qty_per_line" not in cols
    assert settings.high_value_paise == 200_000
    assert settings.max_qty_per_line == 15


def test_budget_and_high_value_threshold_are_independent() -> None:
    user = _make_user(budget_paise=40_000)  # ₹400 preferred budget
    rest = _make_restaurant()

    # Case 1: ₹1,000 (> ₹400 budget, < ₹2,000 threshold)
    d1 = _make_dish("D1", price_paise=20_000)
    c1 = Cart(id=uuid.uuid4(), user_id=user.id, restaurant_id=rest.id, status="ACTIVE",
              items=[CartItem(cart_id=uuid.uuid4(), dish_id="D1", qty=5)])
    out1 = build_cart_out(c1, rest, {"D1": d1}, user)
    assert out1.exceeds_budget is True
    assert out1.requires_high_value_ack is False
    assert check_high_value_ack(total_paise=out1.total_paise, ack_high_value=False).allowed

    # Case 2: Exactly ₹2,000 (> ₹400 budget, == ₹2,000 threshold -> NOT high-value)
    c2 = Cart(id=uuid.uuid4(), user_id=user.id, restaurant_id=rest.id, status="ACTIVE",
              items=[CartItem(cart_id=uuid.uuid4(), dish_id="D1", qty=10)])
    out2 = build_cart_out(c2, rest, {"D1": d1}, user)
    assert out2.total_paise == 200_000
    assert out2.exceeds_budget is True
    assert out2.requires_high_value_ack is False
    assert check_high_value_ack(total_paise=200_000, ack_high_value=False).allowed

    # Case 3: ₹2,500 (> ₹400 budget AND > ₹2,000 threshold -> warning cites both amounts)
    d2 = _make_dish("D2", price_paise=25_000)
    c3 = Cart(id=uuid.uuid4(), user_id=user.id, restaurant_id=rest.id, status="ACTIVE",
              items=[CartItem(cart_id=uuid.uuid4(), dish_id="D2", qty=10)])
    out3 = build_cart_out(c3, rest, {"D2": d2}, user)
    assert out3.total_paise == 250_000
    assert out3.exceeds_budget is True
    assert out3.requires_high_value_ack is True
    assert any("₹2,500" in w and "₹2,000" in w for w in out3.warnings)
    assert exceeds_default_budget(out3.total_paise, user.default_budget_paise)


async def test_max_qty_15_enforced_in_cart_service(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _make_user(budget_paise=500_000)
    rest = _make_restaurant()
    d1 = _make_dish("D1", price_paise=10_000)
    d2 = _make_dish("D2", price_paise=10_000)

    monkeypatch.setattr("app.services.cart_service.cache_get_json", AsyncMock(return_value=None))
    monkeypatch.setattr("app.services.cart_service.cache_set_json", AsyncMock(return_value=True))
    monkeypatch.setattr("app.services.cart_service.cache_delete", AsyncMock(return_value=True))
    monkeypatch.setattr(
        "app.services.group_order_service.sync_owner_cart_mutation",
        AsyncMock(return_value=None),
    )

    cart = Cart(
        id=uuid.uuid4(),
        user_id=user.id,
        restaurant_id=rest.id,
        status=CartStatus.ACTIVE.value,
        items=[],
    )
    session = _FakeSession(dishes={"D1": d1}, restaurants={rest.id: rest}, active_cart=cart)

    # qty=1 and qty=15 allowed
    out1 = await add_or_set_cart_item(session, user, dish_id="D1", qty=1, mode="set")  # type: ignore[arg-type]
    assert out1.item_count == 1
    out15 = await add_or_set_cart_item(session, user, dish_id="D1", qty=15, mode="set")  # type: ignore[arg-type]
    assert out15.item_count == 15

    # Updating existing line from 15 -> 16 via mode='add' rejected
    with pytest.raises(AppError) as add_err:
        await add_or_set_cart_item(session, user, dish_id="D1", qty=1, mode="add")  # type: ignore[arg-type]
    assert add_err.value.code == ErrorCode.QTY_LIMIT_EXCEEDED.value
    assert "15" in add_err.value.message and "reduce" in add_err.value.message.lower()
    assert cart.items[0].qty == 15  # Never silently mutated/truncated

    # mode='set' qty=16 and qty=25 rejected
    for bad_qty in (16, 25):
        with pytest.raises(AppError) as err:
            await add_or_set_cart_item(session, user, dish_id="D1", qty=bad_qty, mode="set")  # type: ignore[arg-type]
        assert err.value.code == ErrorCode.QTY_LIMIT_EXCEEDED.value
        assert err.value.details["max_qty_per_line"] == 15

    # Multiple distinct items each up to 15 allowed (15 + 15 = 30 <= 50 cart cap)
    session_multi = _FakeSession(
        dishes={"D2": d2, "D1": d1},
        restaurants={rest.id: rest},
        active_cart=cart,
    )
    out_multi = await add_or_set_cart_item(session_multi, user, dish_id="D2", qty=15, mode="set")  # type: ignore[arg-type]
    assert out_multi.item_count == 30


async def test_preview_and_place_order_reject_invalid_qty_16_in_cart() -> None:
    user = _make_user(budget_paise=500_000)
    rest = _make_restaurant()
    d1 = _make_dish("D1", price_paise=10_000)
    cart_id = uuid.uuid4()
    tampered_cart = Cart(
        id=cart_id,
        user_id=user.id,
        restaurant_id=rest.id,
        status=CartStatus.ACTIVE.value,
        items=[CartItem(cart_id=cart_id, dish_id="D1", qty=16)],
    )
    session = _FakeSession(
        dishes={"D1": d1},
        restaurants={rest.id: rest},
        active_cart=tampered_cart,
    )

    with pytest.raises(AppError) as prev_err:
        await create_order_preview(session, user)  # type: ignore[arg-type]
    assert prev_err.value.code == ErrorCode.QTY_LIMIT_EXCEEDED.value

    addr_snap = address_snapshot_for_user(user)
    cart_hash = compute_cart_hash(
        restaurant_id=rest.id,
        items=[("D1", 16, d1.price_paise)],
        address_snapshot=addr_snap,
    )
    conf = OrderConfirmation(
        id=uuid.uuid4(),
        user_id=user.id,
        cart_id=cart_id,
        cart_hash=cart_hash,
        total_paise=160_000,
        requires_ack=False,
        expires_at=datetime.now(tz=UTC) + timedelta(minutes=5),
    )
    place_session = _FakeSession(
        dishes={"D1": d1},
        restaurants={rest.id: rest},
        active_cart=tampered_cart,
        confirmation=conf,
    )
    with pytest.raises(AppError) as place_err:
        await place_order(place_session, user, confirmation_id=conf.id, ack_high_value=True)  # type: ignore[arg-type]
    assert place_err.value.code == ErrorCode.QTY_LIMIT_EXCEEDED.value
    assert place_session.rolled_back is True


def test_system_prompt_documents_bulk_high_value_and_max_15_rules() -> None:
    prompt = build_system_message(
        diet="veg",
        allergens=[],
        city="Pune",
        budget_inr=400,
        memories=[],
    )
    assert "15 units" in prompt
    assert "AUTOMATICALLY call preview_order" in prompt
    assert "₹2,000 confirmation threshold" in prompt
    assert "bulk/explicit-quantity" in prompt


async def test_place_order_rejects_when_max_active_orders_reached() -> None:
    """A user may hold at most settings.max_active_orders active orders at once."""
    user = _make_user(budget_paise=500_000)
    rest = _make_restaurant()
    d1 = _make_dish("D1", price_paise=10_000)
    cart_id = uuid.uuid4()
    cart = Cart(
        id=cart_id,
        user_id=user.id,
        restaurant_id=rest.id,
        status=CartStatus.ACTIVE.value,
        items=[CartItem(cart_id=cart_id, dish_id="D1", qty=1)],
    )
    addr_snap = address_snapshot_for_user(user)
    cart_hash = compute_cart_hash(
        restaurant_id=rest.id,
        items=[("D1", 1, d1.price_paise)],
        address_snapshot=addr_snap,
    )
    conf = OrderConfirmation(
        id=uuid.uuid4(),
        user_id=user.id,
        cart_id=cart_id,
        cart_hash=cart_hash,
        total_paise=10_000,
        requires_ack=False,
        expires_at=datetime.now(tz=UTC) + timedelta(minutes=5),
    )
    session = _FakeSession(
        dishes={"D1": d1},
        restaurants={rest.id: rest},
        active_cart=cart,
        confirmation=conf,
        active_orders=settings.max_active_orders,
    )

    with pytest.raises(AppError) as err:
        await place_order(session, user, confirmation_id=conf.id)  # type: ignore[arg-type]

    assert err.value.code == ErrorCode.ORDER_LIMIT_EXCEEDED.value
    assert session.rolled_back is True
    assert settings.max_active_orders == 3


def test_system_prompt_documents_order_limit_tracking_and_cancel_rules() -> None:
    prompt = build_system_message(
        diet="veg",
        allergens=[],
        city="Pune",
        budget_inr=400,
        memories=[],
    )
    assert "ORDER_LIMIT_EXCEEDED" in prompt
    assert "track_order" in prompt
    assert "cancel_order" in prompt
