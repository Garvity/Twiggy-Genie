"""Unit tests for cart totals, guardrail warnings, and cart service safety checks (no DB)."""

from __future__ import annotations

import uuid

import pytest

from app.core.errors import AppError
from app.guardrails import ErrorCode
from app.models import Cart, CartItem, CartStatus, Dish, Restaurant, User
from app.services.cart_service import add_or_set_cart_item, build_cart_out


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
        city="Bengaluru",
        lat=12.968,
        lng=77.587,
        diet=diet,
        allergens=allergens or [],
        default_budget_paise=budget_paise,
    )


class _StubScalars:
    def __init__(self, items: list[object]) -> None:
        self._items = items

    def first(self) -> object | None:
        return self._items[0] if self._items else None

    def all(self) -> list[object]:
        return self._items


class _StubSession:
    """Minimal in-memory session stub to verify cart_service error paths without Postgres."""

    def __init__(
        self,
        *,
        dishes: dict[str, Dish],
        restaurants: dict[str, Restaurant],
        active_cart: Cart | None = None,
    ) -> None:
        self.dishes = dishes
        self.restaurants = restaurants
        self.active_cart = active_cart

    async def get(self, model: object, pk: str) -> object | None:
        if model is Dish:
            return self.dishes.get(pk)
        if model is Restaurant:
            return self.restaurants.get(pk)
        return None

    async def scalars(self, _stmt: object) -> _StubScalars:
        if self.active_cart is not None and self.active_cart.status == CartStatus.ACTIVE.value:
            return _StubScalars([self.active_cart])
        return _StubScalars([])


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

    with pytest.raises(AppError) as qty_err:
        await add_or_set_cart_item(
            session, user, dish_id="D0001", qty=25, mode="set"  # type: ignore[arg-type]
        )
    assert qty_err.value.code == ErrorCode.QTY_LIMIT_EXCEEDED.value
