"""Unit tests for the /api/maps geocoding proxy endpoints."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.main import app
from app.models import User
from app.services.mapping_service import PlaceResult

PLACE = PlaceResult(
    label="HSR Layout, Bengaluru",
    address_line="27th Main Rd, HSR Layout",
    area="HSR Layout",
    city="Bengaluru",
    state="Karnataka",
    pincode="560102",
    lat=12.9121,
    lng=77.6446,
)


def _fake_user() -> User:
    return User(
        id=uuid.uuid4(),
        name="Tester",
        city="Bengaluru",
        address="HSR Layout",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )


@pytest.fixture(autouse=True)
def _clean_overrides() -> object:
    yield
    app.dependency_overrides.clear()


def test_maps_endpoints_require_auth() -> None:
    client = TestClient(app)
    assert client.get("/api/maps/search", params={"q": "HSR Layout"}).status_code == 401
    assert (
        client.get("/api/maps/reverse", params={"lat": 12.9, "lng": 77.6}).status_code == 401
    )


def test_search_returns_places(monkeypatch: pytest.MonkeyPatch) -> None:
    app.dependency_overrides[get_current_user] = _fake_user

    async def _fake_search(query: str, *, city: str | None = None, limit: int = 5):
        assert query == "HSR Layout"
        assert city == "Bengaluru"
        return [PLACE]

    monkeypatch.setattr("app.api.routes.maps.search_places", _fake_search)

    res = TestClient(app).get(
        "/api/maps/search", params={"q": "HSR Layout", "city": "Bengaluru"}
    )
    assert res.status_code == 200
    body = res.json()
    assert len(body["results"]) == 1
    assert body["results"][0]["area"] == "HSR Layout"
    assert body["results"][0]["lat"] == 12.9121


def test_search_rejects_too_short_queries() -> None:
    app.dependency_overrides[get_current_user] = _fake_user
    res = TestClient(app).get("/api/maps/search", params={"q": "ab"})
    assert res.status_code == 422


def test_reverse_geocode_returns_place_and_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app.dependency_overrides[get_current_user] = _fake_user
    found: dict[str, PlaceResult | None] = {"value": PLACE}

    async def _fake_reverse(lat: float, lng: float):
        return found["value"]

    monkeypatch.setattr("app.api.routes.maps.reverse_geocode", _fake_reverse)

    client = TestClient(app)
    res = client.get("/api/maps/reverse", params={"lat": 12.9121, "lng": 77.6446})
    assert res.status_code == 200
    assert res.json()["pincode"] == "560102"

    # Provider unavailable -> null rather than an error.
    found["value"] = None
    res_none = client.get("/api/maps/reverse", params={"lat": 12.9, "lng": 77.6})
    assert res_none.status_code == 200
    assert res_none.json() is None
