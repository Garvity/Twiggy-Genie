"""Unit tests for the multi-address book service synced to User default fields."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.errors import AppError
from app.main import app
from app.models import User, UserAddress
from app.schemas.address import AddressCreate, AddressUpdate
from app.services.address_service import (
    create_address,
    delete_address,
    list_addresses,
    select_address,
    update_address,
)


class _StubScalars:
    def __init__(self, items: list[UserAddress]) -> None:
        self._items = items

    def all(self) -> list[UserAddress]:
        return self._items


class _StubResult:
    def __init__(self, items: list[UserAddress]) -> None:
        self._items = items

    def scalars(self) -> _StubScalars:
        return _StubScalars(self._items)

    def scalar_one_or_none(self) -> UserAddress | None:
        return self._items[0] if self._items else None


class _FakeAddressSession:
    """In-memory async session stub matching SQLAlchemy execute/add/delete semantics."""

    def __init__(self) -> None:
        self.rows: list[UserAddress] = []

    def _filter_from_stmt(self, stmt: Any) -> list[UserAddress]:
        # Evaluate simple equality criteria compiled from SQLAlchemy where clauses.
        criteria = getattr(stmt, "_where_criteria", ())
        items = list(self.rows)
        for crit in criteria:
            left_name = getattr(getattr(crit, "left", None), "name", None)
            right_val = getattr(getattr(crit, "right", None), "value", None)
            if left_name and right_val is not None:
                items = [row for row in items if getattr(row, left_name) == right_val]
        items.sort(key=lambda r: (not r.is_default, str(r.id)))
        return items

    async def execute(self, stmt: Any) -> _StubResult:
        return _StubResult(self._filter_from_stmt(stmt))

    def add(self, obj: Any) -> None:
        if isinstance(obj, UserAddress) and obj not in self.rows:
            self.rows.append(obj)

    async def delete(self, obj: Any) -> None:
        self.rows = [row for row in self.rows if row is not obj]

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        return None

    async def refresh(self, _obj: Any) -> None:
        return None


def _make_user() -> User:
    return User(
        id=uuid.uuid4(),
        name="Diner",
        city="Bengaluru",
        address=None,
        lat=None,
        lng=None,
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )


async def test_first_address_becomes_default_and_syncs_user_profile() -> None:
    user = _make_user()
    db = _FakeAddressSession()

    created = await create_address(
        db,  # type: ignore[arg-type]
        user,
        AddressCreate(
            label="Home",
            flat_no="4B",
            building="Sunrise Residency",
            street="12th Main",
            area="Indiranagar",
            landmark="Metro Station",
            pincode="560038",
            city="Bangalore",
            phone="+91 9876543210",
        ),
    )

    assert created.is_default is True
    assert created.city == "Bengaluru"
    assert "4B" in created.display_address
    assert "Sunrise Residency" in created.display_address
    assert user.address == created.display_address
    assert user.city == "Bengaluru"
    assert user.lat is not None and user.lng is not None


async def test_select_edit_and_delete_promotes_next_address() -> None:
    user = _make_user()
    db = _FakeAddressSession()

    home = await create_address(
        db,  # type: ignore[arg-type]
        user,
        AddressCreate(
            label="Home",
            flat_no="101",
            area="Koramangala",
            city="Bengaluru",
            phone="9999999999",
        ),
    )
    work = await create_address(
        db,  # type: ignore[arg-type]
        user,
        AddressCreate(
            label="Work",
            flat_no="Floor 5",
            building="Tech Park",
            area="Hitech City",
            city="Hyderabad",
            phone="8888888888",
        ),
    )

    assert home.is_default is True
    assert work.is_default is False

    # Select work as active default.
    selected = await select_address(db, user, work.id)  # type: ignore[arg-type]
    assert selected.is_default is True
    assert user.city == "Hyderabad"

    # Update selected address and verify User mirror refreshes.
    edited = await update_address(
        db,  # type: ignore[arg-type]
        user,
        work.id,
        AddressUpdate(landmark="Cyber Towers", pincode="500081"),
    )
    assert "Cyber Towers" in edited.display_address
    assert user.address == edited.display_address

    # Delete default address -> home is automatically promoted.
    await delete_address(db, user, work.id)  # type: ignore[arg-type]
    remaining = await list_addresses(db, user)  # type: ignore[arg-type]
    assert len(remaining) == 1
    assert remaining[0].id == home.id
    assert remaining[0].is_default is True
    assert user.city == "Bengaluru"


async def test_city_change_with_partial_coord_recomputes_centroid() -> None:
    user = _make_user()
    db = _FakeAddressSession()

    addr = await create_address(
        db,  # type: ignore[arg-type]
        user,
        AddressCreate(
            label="Home",
            flat_no="10",
            area="Indiranagar",
            city="Bengaluru",
            lat=12.97,
            lng=77.59,
            phone="9999999999",
        ),
    )

    updated = await update_address(
        db,  # type: ignore[arg-type]
        user,
        addr.id,
        AddressUpdate(city="Hyderabad", lat=17.385),
    )

    # Must not keep Bengaluru longitude (77.59) paired with Hyderabad latitude (17.385).
    assert updated.city == "Hyderabad"
    assert updated.lng is not None and updated.lng > 78.0
    assert user.lng == updated.lng


async def test_user_cannot_modify_another_users_address() -> None:
    user_a = _make_user()
    user_b = _make_user()
    db = _FakeAddressSession()

    addr = await create_address(
        db,  # type: ignore[arg-type]
        user_a,
        AddressCreate(
            label="Home",
            flat_no="12",
            area="Bandra",
            city="Mumbai",
            phone="9876543210",
        ),
    )

    with pytest.raises(AppError) as exc_info:
        await delete_address(db, user_b, addr.id)  # type: ignore[arg-type]
    assert exc_info.value.status_code == 404
    assert exc_info.value.code == "ADDRESS_NOT_FOUND"


def test_address_routes_require_auth() -> None:
    client = TestClient(app)
    assert client.get("/api/profile/addresses").status_code == 401
    assert (
        client.post(
            "/api/profile/addresses",
            json={
                "label": "Home",
                "flat_no": "1",
                "area": "MG Road",
                "city": "Pune",
                "phone": "9999999999",
            },
        ).status_code
        == 401
    )


async def test_map_selected_coordinates_are_persisted_and_synced() -> None:
    """Coordinates picked on the map are stored and become the effective user location."""
    user = _make_user()
    db = _FakeAddressSession()

    created = await create_address(
        db,  # type: ignore[arg-type]
        user,
        AddressCreate(
            label="Home",
            flat_no="4B",
            area="HSR Layout",
            city="Bengaluru",
            phone="+91 9876543210",
            lat=12.9121,
            lng=77.6446,
        ),
    )

    assert created.lat == 12.9121
    assert created.lng == 77.6446
    assert created.state == "Karnataka"
    # The active address drives the effective user coordinates used for ETA.
    assert user.lat == 12.9121
    assert user.lng == 77.6446


async def test_switching_the_default_address_updates_effective_coordinates() -> None:
    user = _make_user()
    db = _FakeAddressSession()

    home = await create_address(
        db,  # type: ignore[arg-type]
        user,
        AddressCreate(
            label="Home",
            flat_no="101",
            area="Koramangala",
            city="Bengaluru",
            phone="+91 9876543210",
            lat=12.9352,
            lng=77.6245,
        ),
    )
    work = await create_address(
        db,  # type: ignore[arg-type]
        user,
        AddressCreate(
            label="Work",
            flat_no="9",
            area="Whitefield",
            city="Bengaluru",
            phone="+91 9876543210",
            lat=12.9698,
            lng=77.7500,
        ),
    )
    assert (user.lat, user.lng) == (12.9352, 77.6245)  # first address is default

    await select_address(db, user, work.id)  # type: ignore[arg-type]

    assert (user.lat, user.lng) == (12.9698, 77.7500)
    assert home.lat == 12.9352  # the other address keeps its own pin


async def test_editing_an_address_updates_its_coordinates() -> None:
    user = _make_user()
    db = _FakeAddressSession()

    home = await create_address(
        db,  # type: ignore[arg-type]
        user,
        AddressCreate(
            label="Home",
            flat_no="101",
            area="Koramangala",
            city="Bengaluru",
            phone="+91 9876543210",
            lat=12.9352,
            lng=77.6245,
        ),
    )

    updated = await update_address(
        db,  # type: ignore[arg-type]
        user,
        home.id,
        AddressUpdate(lat=12.9784, lng=77.6408),
    )

    assert updated.lat == 12.9784
    assert updated.lng == 77.6408
    assert user.lat == 12.9784
    assert user.lng == 77.6408


async def test_missing_coordinates_fall_back_to_the_city_centroid() -> None:
    """Existing users without explicit pin coordinates keep working."""
    user = _make_user()
    db = _FakeAddressSession()

    created = await create_address(
        db,  # type: ignore[arg-type]
        user,
        AddressCreate(
            label="Home",
            flat_no="7",
            area="Indiranagar",
            city="Bengaluru",
            phone="+91 9876543210",
        ),
    )

    assert created.lat is not None and created.lng is not None
    # Centroid of Bengaluru, not the user's exact house.
    assert round(created.lat, 2) == 12.97
    assert round(created.lng, 2) == 77.59
