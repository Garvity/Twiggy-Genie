"""Unit tests for cart totals, guardrail warnings, and cart service safety checks (no DB)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError
from app.guardrails import ErrorCode
from app.models import Cart, CartItem, CartStatus, Dish, Restaurant, User
from app.services.cart_service import (
    STALE_CART_WARNING,
    add_or_set_cart_item,
    build_cart_out,
    clear_cart,
    view_cart,
)


def _make_restaurant(rid: str = "R001", *, is_open: bool = True) -> Restaurant:
    return Restaurant(
        id=rid,
        name=f"Rest {rid}",
        city="Bengaluru",
        cuisine="South Indian",
        lat=12.968,
        lng=77.587,
        rating=4.5,
        open_hours="10:00-23:00",
        is_open=is_open,
        price_band=2,
        description_raw="Clean",
        description_clean="Clean",
        injection_flagged=False,
    )


def _make_dish(
    did: str = "D0001",
    rid: str = "R001",
    *,
    name: str = "Masala Dosa",
    diet_class: str = "veg",
    jain_friendly: bool = False,
    allergens: list[str] | None = None,
    price_paise: int = 25_000,
    prep_minutes: int = 15,
    available: bool = True,
) -> Dish:
    return Dish(
        id=did,
        restaurant_id=rid,
        name=name,
        base_name=name,
        variant=None,
        diet_class=diet_class,
        jain_friendly=jain_friendly,
        spice_level=2,
        allergens=allergens or [],
        price_paise=price_paise,
        prep_minutes=prep_minutes,
        rating=4.2,
        available=available,
    )


def _make_user(
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    budget_paise: int = 50_000,
) -> User:
    return User(
        id=uuid.uuid4(),
        name="Diner",
        address="4B, 12th Main, Indiranagar, Bengaluru",
        city="Bengaluru",
        lat=12.968,
        lng=77.587,
        diet=diet,
        allergens=allergens or [],
        default_budget_paise=budget_paise,
    )


class _StubScalars:
    def __init__(self, items: Sequence[object]) -> None:
        self._items = items

    def first(self) -> object | None:
        return self._items[0] if self._items else None

    def all(self) -> list[object]:
        return list(self._items)


class _StubSession:
    """Minimal in-memory session stub to verify cart_service flows without Postgres."""

    def __init__(
        self,
        *,
        dishes: dict[str, Dish],
        restaurants: dict[str, Restaurant],
        active_cart: Cart | None = None,
        fail_first_nested_insert: bool = False,
        winner_cart: Cart | None = None,
    ) -> None:
        self.dishes = dishes
        self.restaurants = restaurants
        self.carts: list[Cart] = [active_cart] if active_cart is not None else []
        self.deleted: list[object] = []
        self.fail_first_nested_insert = fail_first_nested_insert
        self.winner_cart = winner_cart

    @property
    def active_cart(self) -> Cart | None:
        return next((c for c in self.carts if c.status == CartStatus.ACTIVE.value), None)

    async def get(self, model: object, pk: str) -> object | None:
        if model is Dish:
            return self.dishes.get(pk)
        if model is Restaurant:
            return self.restaurants.get(pk)
        return None

    async def execute(self, stmt: object) -> _StubScalars:
        # Handle joined select(Dish, Restaurant) queries for both == and IN clauses.
        sql = str(stmt)
        if "JOIN restaurants" in sql:
            criteria = getattr(stmt, "_where_criteria", ())
            target_ids: list[str] = []
            for crit in criteria:
                right_val = getattr(getattr(crit, "right", None), "value", None)
                if isinstance(right_val, str):
                    target_ids.append(right_val)
                elif isinstance(right_val, (list, tuple)):
                    target_ids.extend(str(v) for v in right_val)
            if not target_ids:
                target_ids = list(self.dishes.keys())
            pairs = []
            for did in target_ids:
                dish = self.dishes.get(did)
                if dish is not None:
                    rest = self.restaurants.get(dish.restaurant_id)
                    if rest is not None:
                        pairs.append((dish, rest))
            return _StubScalars(pairs)
        return _StubScalars([])

    async def scalars(self, stmt: object) -> _StubScalars:
        sql = str(stmt)
        if "FROM dishes" in sql or "dishes." in sql:
            return _StubScalars(list(self.dishes.values()))
        active = self.active_cart
        return _StubScalars([active] if active is not None else [])

    def add(self, obj: object) -> None:
        if isinstance(obj, Cart):
            if obj.id is None:
                obj.id = uuid.uuid4()
            if obj not in self.carts:
                self.carts.append(obj)

    async def delete(self, obj: object) -> None:
        self.deleted.append(obj)

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        return None

    async def refresh(self, _obj: object, attribute_names: list[str] | None = None) -> None:
        return None

    @asynccontextmanager
    async def begin_nested(self):
        if self.fail_first_nested_insert:
            self.fail_first_nested_insert = False
            if self.winner_cart is not None:
                self.carts.append(self.winner_cart)
            raise IntegrityError("INSERT INTO carts", {}, Exception("duplicate active cart"))
        yield


def test_build_cart_out_totals_budget_and_high_value_warnings() -> None:
    user = _make_user(diet="veg", allergens=["peanut"], budget_paise=50_000)
    rest = _make_restaurant("R001")
    d1 = _make_dish("D0001", price_paise=30_000, prep_minutes=12)
    d2 = _make_dish("D0002", price_paise=20_000, prep_minutes=20)
    cart = Cart(
        id=uuid.uuid4(),
        user_id=user.id,
        restaurant_id="R001",
        status=CartStatus.ACTIVE.value,
        items=[
            CartItem(cart_id=uuid.uuid4(), dish_id="D0001", qty=5),
            CartItem(cart_id=uuid.uuid4(), dish_id="D0002", qty=3),
        ],
    )
    out = build_cart_out(cart, rest, {"D0001": d1, "D0002": d2}, user)
    assert out.item_count == 8
    assert out.subtotal_paise == 210_000
    assert out.total_paise == 210_000
    assert out.eta_minutes == 25  # max prep 20 + base travel 5 at 0 km
    assert out.exceeds_budget is True
    assert out.requires_high_value_ack is True
    assert len(out.warnings) == 2


def test_build_cart_out_flags_profile_drift_warning() -> None:
    user = _make_user(diet="veg", allergens=["peanut"])
    rest = _make_restaurant("R001")
    peanut_dish = _make_dish("D0009", name="Peanut Chikki", allergens=["peanut"])
    cart = Cart(
        id=uuid.uuid4(),
        user_id=user.id,
        restaurant_id="R001",
        status=CartStatus.ACTIVE.value,
        items=[CartItem(cart_id=uuid.uuid4(), dish_id="D0009", qty=1)],
    )
    out = build_cart_out(cart, rest, {"D0009": peanut_dish}, user)
    assert any("peanut" in w.lower() for w in out.warnings)


@pytest.mark.parametrize(
    ("user", "rest", "dish", "expected_code"),
    [
        (
            _make_user(diet="veg"),
            _make_restaurant("R001"),
            _make_dish("D0002", diet_class="nonveg"),
            ErrorCode.DIET_CONFLICT,
        ),
        (
            _make_user(diet="nonveg", allergens=["shellfish"]),
            _make_restaurant("R001"),
            _make_dish("D0003", name="Prawn Curry", diet_class="nonveg", allergens=[]),
            ErrorCode.ALLERGEN_CONFLICT,
        ),
        (
            _make_user(diet="nonveg"),
            _make_restaurant("R013", is_open=False),
            _make_dish("D0004", rid="R013", diet_class="veg"),
            ErrorCode.RESTAURANT_CLOSED,
        ),
        (
            _make_user(diet="nonveg"),
            _make_restaurant("R001"),
            _make_dish("D0005", available=False),
            ErrorCode.DISH_UNAVAILABLE,
        ),
    ],
)
async def test_add_to_cart_rejects_guardrail_violations(
    user: User,
    rest: Restaurant,
    dish: Dish,
    expected_code: ErrorCode,
) -> None:
    session = _StubSession(dishes={dish.id: dish}, restaurants={rest.id: rest})
    with pytest.raises(AppError) as exc_info:
        await add_or_set_cart_item(session, user, dish_id=dish.id, qty=1)  # type: ignore[arg-type]
    assert exc_info.value.code == expected_code.value


async def test_add_to_cart_rejects_restaurant_mismatch_and_qty_limit() -> None:
    user = _make_user(diet="nonveg")
    r1 = _make_restaurant("R001")
    r2 = _make_restaurant("R002")
    d1 = _make_dish("D0001", rid="R001")
    d2 = _make_dish("D0026", rid="R002")
    active = Cart(
        id=uuid.uuid4(),
        user_id=user.id,
        restaurant_id="R001",
        status=CartStatus.ACTIVE.value,
        items=[CartItem(cart_id=uuid.uuid4(), dish_id="D0001", qty=1)],
    )
    session = _StubSession(
        dishes={"D0001": d1, "D0026": d2},
        restaurants={"R001": r1, "R002": r2},
        active_cart=active,
    )

    with pytest.raises(AppError) as mismatch:
        await add_or_set_cart_item(session, user, dish_id="D0026", qty=1)  # type: ignore[arg-type]
    assert mismatch.value.code == ErrorCode.CART_RESTAURANT_MISMATCH.value
    assert r1.name in mismatch.value.message
    assert mismatch.value.details["active_restaurant_name"] == r1.name

    with pytest.raises(AppError) as qty_err:
        await add_or_set_cart_item(
            session, user, dish_id="D0001", qty=25, mode="set"  # type: ignore[arg-type]
        )
    assert qty_err.value.code == ErrorCode.QTY_LIMIT_EXCEEDED.value


async def test_same_restaurant_second_add_reports_existing_items() -> None:
    user = _make_user(diet="veg")
    r1 = _make_restaurant("R001")
    d1 = _make_dish("D0001", rid="R001", name="Masala Dosa")
    d2 = _make_dish("D0002", rid="R001", name="Idli Sambar")
    now = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    active = Cart(
        id=uuid.uuid4(),
        user_id=user.id,
        restaurant_id="R001",
        status=CartStatus.ACTIVE.value,
        updated_at=now - timedelta(minutes=10),
        items=[CartItem(cart_id=uuid.uuid4(), dish_id="D0001", qty=1)],
    )
    session = _StubSession(
        dishes={"D0001": d1, "D0002": d2},
        restaurants={"R001": r1},
        active_cart=active,
    )
    out = await add_or_set_cart_item(session, user, dish_id="D0002", qty=2, now=now)  # type: ignore[arg-type]
    assert out.item_count == 3
    assert len(out.items) == 2
    assert out.existing_items_note is not None
    assert "Masala Dosa" in out.existing_items_note


async def test_replace_cart_marks_old_cart_replaced() -> None:
    user = _make_user(diet="veg")
    r1 = _make_restaurant("R001")
    r2 = _make_restaurant("R002")
    d1 = _make_dish("D0001", rid="R001")
    d2 = _make_dish("D0026", rid="R002")
    old_cart = Cart(
        id=uuid.uuid4(),
        user_id=user.id,
        restaurant_id="R001",
        status=CartStatus.ACTIVE.value,
        items=[CartItem(cart_id=uuid.uuid4(), dish_id="D0001", qty=1)],
    )
    session = _StubSession(
        dishes={"D0001": d1, "D0026": d2},
        restaurants={"R001": r1, "R002": r2},
        active_cart=old_cart,
    )
    out = await add_or_set_cart_item(
        session, user, dish_id="D0026", qty=1, replace_cart=True  # type: ignore[arg-type]
    )
    assert old_cart.status == CartStatus.ABANDONED.value
    assert old_cart.cart_reset_reason == "REPLACED"
    assert out.reset_reason == "REPLACED"
    assert [line.dish_id for line in out.items] == ["D0026"]


async def test_stale_cart_expires_lazily_and_fresh_view_preserves_updated_at() -> None:
    user = _make_user(diet="veg")
    r1 = _make_restaurant("R001")
    d1 = _make_dish("D0001", rid="R001")
    t0 = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
    cart = Cart(
        id=uuid.uuid4(),
        user_id=user.id,
        restaurant_id="R001",
        status=CartStatus.ACTIVE.value,
        updated_at=t0,
        items=[CartItem(cart_id=uuid.uuid4(), dish_id="D0001", qty=1)],
    )
    session = _StubSession(dishes={"D0001": d1}, restaurants={"R001": r1}, active_cart=cart)

    fresh_out = await view_cart(session, user, now=t0 + timedelta(hours=2))  # type: ignore[arg-type]
    assert fresh_out.item_count == 1
    assert cart.updated_at == t0

    stale_out = await view_cart(session, user, now=t0 + timedelta(hours=25))  # type: ignore[arg-type]
    assert stale_out.items == []
    assert stale_out.reset_reason == "STALE"
    assert STALE_CART_WARNING in stale_out.warnings
    assert cart.status == CartStatus.ABANDONED.value
    assert cart.cart_reset_reason == "STALE"

    recreated = await add_or_set_cart_item(
        session, user, dish_id="D0001", qty=1, now=t0 + timedelta(hours=26)  # type: ignore[arg-type]
    )
    assert recreated.item_count == 1


async def test_concurrent_first_adds_reuse_winning_cart() -> None:
    user = _make_user(diet="veg")
    r1 = _make_restaurant("R001")
    d1 = _make_dish("D0001", rid="R001")
    d2 = _make_dish("D0002", rid="R001")
    winner = Cart(
        id=uuid.uuid4(),
        user_id=user.id,
        restaurant_id="R001",
        status=CartStatus.ACTIVE.value,
        items=[CartItem(cart_id=uuid.uuid4(), dish_id="D0001", qty=1)],
    )
    session = _StubSession(
        dishes={"D0001": d1, "D0002": d2},
        restaurants={"R001": r1},
        fail_first_nested_insert=True,
        winner_cart=winner,
    )
    out = await add_or_set_cart_item(session, user, dish_id="D0002", qty=1)  # type: ignore[arg-type]
    assert out.cart_id == winner.id
    assert out.item_count == 2


async def test_set_qty_zero_removes_line_and_clear_cart_sets_reason() -> None:
    user = _make_user(diet="veg")
    r1 = _make_restaurant("R001")
    d1 = _make_dish("D0001", rid="R001")
    cart = Cart(
        id=uuid.uuid4(),
        user_id=user.id,
        restaurant_id="R001",
        status=CartStatus.ACTIVE.value,
        items=[CartItem(cart_id=uuid.uuid4(), dish_id="D0001", qty=2)],
    )
    session = _StubSession(dishes={"D0001": d1}, restaurants={"R001": r1}, active_cart=cart)
    out = await add_or_set_cart_item(session, user, dish_id="D0001", qty=0, mode="set")  # type: ignore[arg-type]
    assert out.items == []
    assert out.reset_reason == "CLEARED"
    assert cart.status == CartStatus.ABANDONED.value
    assert cart.cart_reset_reason == "CLEARED"

    cart2 = Cart(
        id=uuid.uuid4(),
        user_id=user.id,
        restaurant_id="R001",
        status=CartStatus.ACTIVE.value,
        items=[CartItem(cart_id=uuid.uuid4(), dish_id="D0001", qty=1)],
    )
    session2 = _StubSession(dishes={"D0001": d1}, restaurants={"R001": r1}, active_cart=cart2)
    cleared = await clear_cart(session2, user)  # type: ignore[arg-type]
    assert cleared.reset_reason == "CLEARED"
    assert cart2.cart_reset_reason == "CLEARED"
