"""Unit tests for group-ordering authorization, contribution sync, revoke, and expiry."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.errors import AppError
from app.main import app
from app.models import (
    Cart,
    CartItem,
    CartStatus,
    Dish,
    GroupOrder,
    GroupOrderItem,
    GroupOrderMember,
    GroupOrderStatus,
    Restaurant,
    User,
)
from app.services.group_order_service import (
    add_or_set_group_item,
    create_group_order,
    get_group_order,
    join_group_order,
    remove_group_item,
    revoke_group_order,
)


class _ScalarsResult:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def first(self) -> Any:
        return self._items[0] if self._items else None

    def all(self) -> list[Any]:
        return list(self._items)


class _FakeSession:
    """Minimal in-memory AsyncSession double for unit-testing group-order rules."""

    def __init__(
        self,
        *,
        users: dict[uuid.UUID, User],
        restaurants: dict[str, Restaurant],
        dishes: dict[str, Dish],
        carts: list[Cart],
    ) -> None:
        self.users = users
        self.restaurants = restaurants
        self.dishes = dishes
        self.carts = carts
        self.group_orders: list[GroupOrder] = []
        self.committed = 0

    async def get(self, model: Any, ident: Any) -> Any:
        if model is User:
            return self.users.get(ident)
        if model is Restaurant:
            return self.restaurants.get(ident)
        if model is Dish:
            return self.dishes.get(ident)
        return None

    async def scalars(self, stmt: Any) -> _ScalarsResult:
        sql = str(stmt)
        params = stmt.compile().params

        if "FROM group_orders" in sql:
            token = next((v for k, v in params.items() if "share_token" in k), None)
            cart_id = next((v for k, v in params.items() if "cart_id" in k), None)
            owner_id = next((v for k, v in params.items() if "owner_id" in k), None)
            matches = list(self.group_orders)
            if token is not None:
                matches = [g for g in matches if g.share_token == token]
            if cart_id is not None:
                matches = [g for g in matches if g.cart_id == cart_id]
            if owner_id is not None:
                matches = [g for g in matches if g.owner_id == owner_id]
            if "status = " in sql:
                status_val = next((v for k, v in params.items() if "status" in k), None)
                if status_val is not None:
                    matches = [g for g in matches if g.status == status_val]
            return _ScalarsResult(matches)

        if "FROM carts" in sql:
            cart_id = next((v for k, v in params.items() if "id" == k or k.startswith("id_")), None)
            user_id = next((v for k, v in params.items() if "user_id" in k), None)
            status_val = next((v for k, v in params.items() if "status" in k), None)
            matches = list(self.carts)
            if cart_id is not None:
                matches = [c for c in matches if c.id == cart_id]
            if user_id is not None:
                matches = [c for c in matches if c.user_id == user_id]
            if status_val is not None:
                matches = [c for c in matches if c.status == status_val]
            return _ScalarsResult(matches)

        if "FROM dishes" in sql:
            return _ScalarsResult(list(self.dishes.values()))

        return _ScalarsResult([])

    def add(self, obj: Any) -> None:
        if isinstance(obj, GroupOrder) and obj not in self.group_orders:
            self.group_orders.append(obj)

    async def delete(self, _obj: Any) -> None:
        return None

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        self.committed += 1

    async def refresh(self, _obj: Any, attribute_names: list[str] | None = None) -> None:
        del attribute_names
        return None


def _seed_fixture() -> tuple[User, User, Cart, Cart, _FakeSession]:
    now = datetime.now(tz=UTC)
    alice = User(
        id=uuid.uuid4(),
        email="alice@example.com",
        name="Alice",
        city="Bengaluru",
        address="12 Main, Indiranagar",
        lat=12.97,
        lng=77.59,
        diet="veg",
        allergens=["peanut"],
        default_budget_paise=100_000,
    )
    bob = User(
        id=uuid.uuid4(),
        email="bob@example.com",
        name="Bob",
        city="Mumbai",
        address="10 Bandra West",
        lat=19.06,
        lng=72.83,
        diet="nonveg",
        allergens=[],
        default_budget_paise=100_000,
    )
    r1 = Restaurant(
        id="R001",
        name="Spice Hub",
        city="Bengaluru",
        cuisine="North Indian",
        lat=12.97,
        lng=77.59,
        rating=4.5,
        open_hours="09:00-23:00",
        is_open=True,
        price_band=2,
    )
    r2 = Restaurant(
        id="R002",
        name="Other Kitchen",
        city="Bengaluru",
        cuisine="South Indian",
        lat=12.97,
        lng=77.59,
        rating=4.2,
        open_hours="09:00-23:00",
        is_open=True,
        price_band=1,
    )
    d1 = Dish(
        id="D001",
        restaurant_id="R001",
        name="Paneer Tikka",
        base_name="Paneer Tikka",
        diet_class="veg",
        jain_friendly=False,
        spice_level=3,
        allergens=["dairy"],
        price_paise=25000,
        prep_minutes=20,
        rating=4.6,
        available=True,
    )
    d2 = Dish(
        id="D002",
        restaurant_id="R001",
        name="Peanut Curry",
        base_name="Peanut Curry",
        diet_class="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=["peanut"],
        price_paise=22000,
        prep_minutes=20,
        rating=4.0,
        available=True,
    )
    d3 = Dish(
        id="D003",
        restaurant_id="R002",
        name="Masala Dosa",
        base_name="Masala Dosa",
        diet_class="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=[],
        price_paise=15000,
        prep_minutes=15,
        rating=4.4,
        available=True,
    )
    d4 = Dish(
        id="D004",
        restaurant_id="R001",
        name="Garlic Naan",
        base_name="Garlic Naan",
        diet_class="veg",
        jain_friendly=False,
        spice_level=0,
        allergens=["gluten"],
        price_paise=6000,
        prep_minutes=10,
        rating=4.5,
        available=True,
    )

    alice_cart = Cart(
        id=uuid.uuid4(),
        user_id=alice.id,
        restaurant_id="R001",
        status=CartStatus.ACTIVE.value,
        updated_at=now,
        items=[],
    )
    alice_cart.items.append(CartItem(cart_id=alice_cart.id, dish_id="D001", qty=1))

    bob_personal_cart = Cart(
        id=uuid.uuid4(),
        user_id=bob.id,
        restaurant_id="R002",
        status=CartStatus.ACTIVE.value,
        updated_at=now,
        items=[],
    )
    bob_personal_cart.items.append(CartItem(cart_id=bob_personal_cart.id, dish_id="D003", qty=2))

    session = _FakeSession(
        users={alice.id: alice, bob.id: bob},
        restaurants={"R001": r1, "R002": r2},
        dishes={"D001": d1, "D002": d2, "D003": d3, "D004": d4},
        carts=[alice_cart, bob_personal_cart],
    )
    return alice, bob, alice_cart, bob_personal_cart, session


async def test_group_order_lifecycle_permissions_and_personal_cart_isolation() -> None:
    alice, bob, alice_cart, bob_cart, session = _seed_fixture()  # type: ignore[assignment]
    now = datetime.now(tz=UTC)

    created = await create_group_order(session, alice, now=now)  # type: ignore[arg-type]
    assert created.status == "OPEN"
    assert created.share_token
    assert created.is_owner is True
    assert created.can_checkout is True
    assert created.item_count == 1

    # Idempotent create returns the same open session.
    created_again = await create_group_order(session, alice, now=now)  # type: ignore[arg-type]
    assert created_again.id == created.id

    token = created.share_token

    # Non-member cannot add items before joining.
    with pytest.raises(AppError) as join_err:
        await add_or_set_group_item(
            session, token, bob, dish_id="D004", qty=1, now=now  # type: ignore[arg-type]
        )
    assert join_err.value.code == "GROUP_JOIN_REQUIRED"

    # Participant joins without modifying Bob's personal cart.
    joined = await join_group_order(session, token, bob, now=now)  # type: ignore[arg-type]
    assert joined.is_owner is False
    assert joined.can_checkout is False
    assert joined.share_token is None  # not re-exposed for non-owners
    assert joined.member_count == 2
    assert bob_cart.restaurant_id == "R002"
    assert bob_cart.items[0].qty == 2

    # Wrong restaurant blocked.
    with pytest.raises(AppError) as rest_err:
        await add_or_set_group_item(
            session, token, bob, dish_id="D003", qty=1, now=now  # type: ignore[arg-type]
        )
    assert rest_err.value.code == "CART_RESTAURANT_MISMATCH"

    # Host allergen (peanut) blocked so host checkout remains valid.
    with pytest.raises(AppError) as alg_err:
        await add_or_set_group_item(
            session, token, bob, dish_id="D002", qty=1, now=now  # type: ignore[arg-type]
        )
    assert alg_err.value.code == "ALLERGEN_CONFLICT"

    # Bob adds a safe dish -> owner's cart gets aggregated items!
    after_bob = await add_or_set_group_item(
        session, token, bob, dish_id="D001", qty=2, now=now  # type: ignore[arg-type]
    )
    assert after_bob.item_count == 3
    owner_paneer = next(ci for ci in alice_cart.items if ci.dish_id == "D001")
    assert owner_paneer.qty == 3  # 1 (Alice) + 2 (Bob)

    # Bob cannot modify or delete Alice's contribution.
    with pytest.raises(AppError) as edit_err:
        await add_or_set_group_item(
            session,
            token,
            bob,
            dish_id="D001",
            qty=1,
            mode="set",
            member_user_id=alice.id,
            now=now,  # type: ignore[arg-type]
        )
    assert edit_err.value.status_code == 403

    with pytest.raises(AppError) as del_err:
        await remove_group_item(
            session, token, bob, "D001", member_user_id=alice.id, now=now  # type: ignore[arg-type]
        )
    assert del_err.value.status_code == 403

    # Bob cannot revoke the link.
    with pytest.raises(AppError) as rev_err:
        await revoke_group_order(session, token, bob, now=now)  # type: ignore[arg-type]
    assert rev_err.value.status_code == 403

    # Owner CAN remove Bob's contribution -> owner's cart drops back to Alice's 1 item.
    after_owner_rm = await remove_group_item(
        session, token, alice, "D001", member_user_id=bob.id, now=now  # type: ignore[arg-type]
    )
    assert after_owner_rm.item_count == 1
    assert next(ci for ci in alice_cart.items if ci.dish_id == "D001").qty == 1

    # Bob's personal cart is still untouched.
    assert bob_cart.restaurant_id == "R002"
    assert bob_cart.items[0].dish_id == "D003"
    assert bob_cart.items[0].qty == 2

    # Owner revokes link -> subsequent reads return 410 GROUP_ORDER_REVOKED.
    revoked = await revoke_group_order(session, token, alice, now=now)  # type: ignore[arg-type]
    assert revoked.status == "REVOKED"
    with pytest.raises(AppError) as gone_err:
        await get_group_order(session, token, bob, now=now)  # type: ignore[arg-type]
    assert gone_err.value.status_code == 410
    assert gone_err.value.code == "GROUP_ORDER_REVOKED"


async def test_group_order_empty_cart_and_expiry() -> None:
    alice, bob, alice_cart, _bob_cart, session = _seed_fixture()  # type: ignore[assignment]
    alice_cart.items = []
    with pytest.raises(AppError) as empty_err:
        await create_group_order(session, alice)  # type: ignore[arg-type]
    assert empty_err.value.code == "CART_EMPTY"

    # Seed valid cart & create, then jump past expiry.
    alice_cart.items = [CartItem(cart_id=alice_cart.id, dish_id="D001", qty=1)]
    now = datetime.now(tz=UTC)
    created = await create_group_order(session, alice, now=now)  # type: ignore[arg-type]
    assert created.share_token
    later = now + timedelta(hours=3)
    with pytest.raises(AppError) as exp_err:
        await get_group_order(session, created.share_token, bob, now=later)  # type: ignore[arg-type]
    assert exp_err.value.status_code == 410
    assert exp_err.value.code == "GROUP_ORDER_EXPIRED"


def test_group_order_routes_require_auth() -> None:
    client = TestClient(app)
    assert client.post("/api/group-orders").status_code == 401
    assert client.get("/api/group-orders/active").status_code == 401
    assert client.get("/api/group-orders/fake-token").status_code == 401
    assert client.post("/api/group-orders/fake-token/join").status_code == 401
    assert client.post("/api/group-orders/fake-token/revoke").status_code == 401
    # Silence unused imports check for ORM classes referenced in model tests.
    assert GroupOrder.__tablename__ == "group_orders"
    assert GroupOrderMember.__tablename__ == "group_order_members"
    assert GroupOrderItem.__tablename__ == "group_order_items"
    assert GroupOrderStatus.OPEN.value == "OPEN"
