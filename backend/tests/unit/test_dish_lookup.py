"""Unit tests for batch dish lookup (Cloudinary image restoration) with Redis cache."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import Dish, Restaurant
from app.services import restaurant_service


class _FakeResult:
    def __init__(self, rows: list[tuple[Dish, Restaurant]]) -> None:
        self._rows = rows

    def all(self) -> list[tuple[Dish, Restaurant]]:
        return self._rows


class _FakeDb:
    def __init__(self, rows: list[tuple[Dish, Restaurant]]) -> None:
        self._rows = rows
        self.calls = 0

    async def execute(self, _stmt: Any) -> _FakeResult:
        self.calls += 1
        return _FakeResult(self._rows)


async def test_lookup_dishes_uses_redis_cache_for_subsequent_reads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store: dict[str, Any] = {}

    async def _fake_get(key: str) -> Any | None:
        return store.get(key)

    async def _fake_set(key: str, val: Any, ttl_seconds: int | None = None) -> bool:
        store[key] = val
        return True

    monkeypatch.setattr(restaurant_service, "cache_get_json", _fake_get)
    monkeypatch.setattr(restaurant_service, "cache_set_json", _fake_set)

    rest = Restaurant(
        id="R001",
        name="Chaat Hub 1",
        city="Bengaluru",
        cuisine="Street Food",
        lat=12.97,
        lng=77.59,
        rating=4.6,
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
        description_raw="",
        description_clean="",
        injection_flagged=False,
    )
    dish = Dish(
        id="D0001",
        restaurant_id="R001",
        name="Rava Upma",
        base_name="Rava Upma",
        variant=None,
        diet_class="veg",
        jain_friendly=True,
        spice_level=1,
        allergens=[],
        price_paise=15_000,
        prep_minutes=10,
        rating=4.5,
        available=True,
        image_url="https://res.cloudinary.com/demo/image/upload/rava_upma.jpg",
    )

    db = _FakeDb([(dish, rest)])

    # First read misses cache -> hits DB and populates Redis cache.
    first = await restaurant_service.lookup_dishes(db, ["d0001", "D0001"])  # type: ignore[arg-type]
    assert db.calls == 1
    assert len(first) == 1
    assert first[0].image_url == dish.image_url
    assert first[0].restaurant_rating == 4.6
    assert "twiggy:dish_meta:D0001" in store

    # Second read hits Redis cache -> zero additional DB queries.
    second = await restaurant_service.lookup_dishes(db, ["D0001"])  # type: ignore[arg-type]
    assert db.calls == 1
    assert second[0].id == "D0001"


def test_lookup_dishes_endpoint_requires_auth() -> None:
    client = TestClient(app)
    res = client.post("/api/restaurants/dishes/lookup", json={"dish_ids": ["D0001"]})
    assert res.status_code == 401
