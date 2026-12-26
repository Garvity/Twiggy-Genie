"""Unit tests for time-based and WeatherAPI.com context recommendation service."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.models import User
from app.services import context_service
from app.services.context_service import (
    build_food_context,
    classify_meal_period,
    classify_weather,
    fetch_weather_for_user,
)


def _make_cfg(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "_env_file": None,
        "DATABASE_URL": "postgresql+asyncpg://twiggy:pw@localhost:5433/twiggy_test",
        "DATABASE_URL_DIRECT": "",
        "JWT_SECRET": "test-secret",
        "DEFAULT_TZ": "Asia/Kolkata",
        "WEATHER_API_KEY": "weather-test-key",
        "WEATHER_CACHE_TTL_SECONDS": 900,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[call-arg]


def _make_user(**overrides: Any) -> User:
    defaults: dict[str, Any] = {
        "id": uuid.uuid4(),
        "name": "Garv",
        "city": "Bengaluru",
        "address": "4B, Indiranagar, Bengaluru",
        "lat": 12.9716,
        "lng": 77.5946,
        "diet": "veg",
        "allergens": [],
        "default_budget_paise": 50_000,
    }
    defaults.update(overrides)
    return User(**defaults)


@pytest.mark.parametrize(
    ("hour", "minute", "expected_period"),
    [
        (7, 30, "breakfast"),
        (12, 15, "lunch"),
        (17, 0, "evening_snacks"),
        (20, 30, "dinner"),
        (23, 45, "late_night"),
        (2, 0, "late_night"),
    ],
)
def test_classify_meal_period(hour: int, minute: int, expected_period: str) -> None:
    dt = datetime(2026, 12, 26, hour, minute, tzinfo=ZoneInfo("Asia/Kolkata"))
    period, label, hint = classify_meal_period(dt)
    assert period == expected_period
    assert label
    assert hint


def test_classify_weather_categories() -> None:
    rain_cat, rain_hint = classify_weather(
        temp_c=23.0, condition_text="Light rain", condition_code=1183, precip_mm=2.5, humidity=88
    )
    assert rain_cat == "rainy"
    assert "chai" in rain_hint.lower()

    hot_cat, _ = classify_weather(
        temp_c=35.0, condition_text="Sunny", condition_code=1000, precip_mm=0.0, humidity=40
    )
    assert hot_cat == "hot"

    cold_cat, _ = classify_weather(
        temp_c=14.0, condition_text="Clear", condition_code=1000, precip_mm=0.0, humidity=55
    )
    assert cold_cat == "cold"

    humid_cat, _ = classify_weather(
        temp_c=28.0, condition_text="Partly cloudy", condition_code=1003, precip_mm=0.0, humidity=85
    )
    assert humid_cat == "humid"

    pleasant_cat, _ = classify_weather(
        temp_c=24.0, condition_text="Clear", condition_code=1000, precip_mm=0.0, humidity=55
    )
    assert pleasant_cat == "pleasant"


async def test_weather_skipped_without_saved_address_or_api_key() -> None:
    called = False

    def _handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
        snap, reason = await fetch_weather_for_user(
            _make_user(address=None, city=""),
            cfg=_make_cfg(),
            http_client=client,
        )
        assert snap is None
        assert reason == "no_saved_address"
        assert called is False

        snap2, reason2 = await fetch_weather_for_user(
            _make_user(),
            cfg=_make_cfg(WEATHER_API_KEY=""),
            http_client=client,
        )
        assert snap2 is None
        assert reason2 == "not_configured"
        assert called is False


async def test_weather_fetches_caches_and_degrades_on_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store: dict[str, Any] = {}
    calls = 0

    async def _fake_get(key: str) -> Any:
        return store.get(key)

    async def _fake_set(key: str, val: Any, ttl_seconds: int | None = None) -> bool:
        assert ttl_seconds == 900
        store[key] = val
        return True

    monkeypatch.setattr(context_service, "cache_get_json", _fake_get)
    monkeypatch.setattr(context_service, "cache_set_json", _fake_set)

    def _ok_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert "current.json" in str(request.url)
        assert request.url.params.get("q") == "12.97,77.59"
        return httpx.Response(
            200,
            json={
                "location": {"name": "Bengaluru"},
                "current": {
                    "temp_c": 22.0,
                    "feelslike_c": 22.5,
                    "humidity": 84,
                    "precip_mm": 3.2,
                    "condition": {"text": "Patchy rain possible", "code": 1063},
                },
            },
        )

    user = _make_user()
    async with httpx.AsyncClient(transport=httpx.MockTransport(_ok_handler)) as client:
        first, reason1 = await fetch_weather_for_user(user, cfg=_make_cfg(), http_client=client)
        second, reason2 = await fetch_weather_for_user(user, cfg=_make_cfg(), http_client=client)

    assert calls == 1
    assert reason1 is None and reason2 is None
    assert first is not None and second is not None
    assert first.category == "rainy"
    assert second.location_name == "Bengaluru"

    # Failure degrades gracefully.
    store.clear()

    def _fail_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"message": "down"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_fail_handler)) as client:
        ctx = await build_food_context(
            user,
            now=datetime(2026, 12, 26, 17, 15, tzinfo=ZoneInfo("Asia/Kolkata")),
            cfg=_make_cfg(),
            http_client=client,
        )
    assert ctx.meal_period == "evening_snacks"
    assert ctx.weather is None
    assert ctx.weather_reason == "unavailable"
    lines = "\n".join(ctx.summary_lines())
    assert "Evening Snacks" in lines
    assert "temporarily unavailable" in lines


def test_chat_context_route_requires_auth() -> None:
    client = TestClient(app)
    res = client.get("/api/chat/context")
    assert res.status_code == 401
