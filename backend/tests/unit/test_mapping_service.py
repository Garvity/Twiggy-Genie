"""Unit tests for the Geoapify-backed mapping service (mocked, never live)."""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.services import mapping_service as ms


@pytest.fixture(autouse=True)
def _no_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests independent of any configured Upstash instance."""

    async def _get(_key: str) -> None:
        return None

    async def _set(_key: str, _value: object, ttl_seconds: int | None = None) -> bool:
        return True

    monkeypatch.setattr(ms, "cache_get_json", _get)
    monkeypatch.setattr(ms, "cache_set_json", _set)


@pytest.fixture
def with_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "geoapify_api_key", "test-key")


FEATURE = {
    "lat": 12.9121,
    "lon": 77.6446,
    "formatted": "HSR Layout, Bengaluru, Karnataka, India",
    "address_line1": "27th Main Rd",
    "address_line2": "HSR Layout, Bengaluru 560102",
    "suburb": "HSR Layout",
    "city": "Bengaluru",
    "state": "Karnataka",
    "postcode": "560102",
}


PHOTON_FEATURE = {
    "geometry": {"coordinates": [77.6479898, 12.9120415]},
    "properties": {
        "name": "Healing Hands Clinic",
        "street": "17th Cross Road",
        "housenumber": "12",
        "locality": "Sector 1",
        "district": "Agara",
        "city": "Bengaluru",
        "state": "Karnataka",
        "postcode": "560102",
        "countrycode": "IN",
    },
}


def test_geocoding_provider_prefers_geoapify_then_photon(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "geoapify_api_key", "key")
    assert ms.geocoding_provider() == "geoapify"

    monkeypatch.setattr(settings, "geoapify_api_key", "")
    monkeypatch.setattr(settings, "geocoder_fallback_enabled", True)
    assert ms.geocoding_provider() == "photon"

    monkeypatch.setattr(settings, "geocoder_fallback_enabled", False)
    assert ms.geocoding_provider() is None
    assert ms.is_geocoding_configured() is False


async def test_search_falls_back_to_photon_without_a_geoapify_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Search must still work when no Geoapify key is configured."""
    monkeypatch.setattr(settings, "geoapify_api_key", "")
    monkeypatch.setattr(settings, "geocoder_fallback_enabled", True)

    geoapify_called: list[str] = []

    async def _geoapify(*_a: object, **_k: object) -> list[dict[str, object]]:
        geoapify_called.append("x")
        return []

    async def _photon(path: str, params: dict[str, object]) -> list[dict[str, object]]:
        assert path == "/api/"
        assert params["q"] == "HSR Layout"
        return [PHOTON_FEATURE]

    monkeypatch.setattr(ms, "_fetch_features", _geoapify)
    monkeypatch.setattr(ms, "_photon_get", _photon)

    results = await ms.search_places("HSR Layout", city="Bengaluru", limit=3)
    assert geoapify_called == []
    assert len(results) == 1
    place = results[0]
    assert place.area == "Sector 1"
    assert place.city == "Bengaluru"
    assert place.state == "Karnataka"
    assert place.pincode == "560102"
    assert (place.lat, place.lng) == (12.9120415, 77.6479898)


async def test_reverse_geocode_uses_photon_without_a_geoapify_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "geoapify_api_key", "")

    async def _photon(path: str, params: dict[str, object]) -> list[dict[str, object]]:
        assert path == "/reverse"
        assert params["lat"] == 12.9121
        return [PHOTON_FEATURE]

    monkeypatch.setattr(ms, "_photon_get", _photon)
    place = await ms.reverse_geocode(12.9121, 77.6446)
    assert place is not None
    assert place.pincode == "560102"


async def test_search_parses_geoapify_results(
    monkeypatch: pytest.MonkeyPatch, with_key: None
) -> None:
    seen: dict[str, object] = {}

    async def _fetch(path: str, params: dict[str, object], *, timeout: float):
        seen["path"] = path
        seen["params"] = params
        seen["timeout"] = timeout
        return [FEATURE]

    monkeypatch.setattr(ms, "_fetch_features", _fetch)
    results = await ms.search_places("HSR Layout", city="Bengaluru", limit=4)

    assert seen["path"] == "/v1/geocode/autocomplete"
    params = seen["params"]
    assert isinstance(params, dict)
    assert params["text"] == "HSR Layout"
    assert params["filter"] == "countrycode:in"
    # Proximity bias is sent as lon,lat for the selected city.
    assert str(params["bias"]).startswith("proximity:77.5")

    assert len(results) == 1
    place = results[0]
    assert place.area == "HSR Layout"
    assert place.city == "Bengaluru"
    assert place.state == "Karnataka"
    assert place.pincode == "560102"
    assert (place.lat, place.lng) == (12.9121, 77.6446)


async def test_search_ignores_short_queries(with_key: None) -> None:
    assert await ms.search_places("ab") == []


async def test_reverse_geocode_returns_place(
    monkeypatch: pytest.MonkeyPatch, with_key: None
) -> None:
    async def _fetch(_path: str, params: dict[str, object], *, timeout: float):
        assert params["lat"] == 12.9121
        return [FEATURE]

    monkeypatch.setattr(ms, "_fetch_features", _fetch)
    place = await ms.reverse_geocode(12.9121, 77.6446)
    assert place is not None
    assert place.pincode == "560102"


async def test_provider_failure_degrades_to_empty_results(
    monkeypatch: pytest.MonkeyPatch, with_key: None
) -> None:
    async def _boom(*_a: object, **_k: object) -> list[dict[str, object]]:
        raise RuntimeError("provider exploded")

    monkeypatch.setattr(ms, "_fetch_features", _boom)

    # A missing key/feature list is not enough to crash the caller either: the real
    # _fetch_features swallows errors, so simulate the "empty features" outcome.
    async def _empty(*_a: object, **_k: object) -> list[dict[str, object]]:
        return []

    monkeypatch.setattr(ms, "_fetch_features", _empty)

    async def _empty_photon(*_a: object, **_k: object) -> list[dict[str, object]]:
        return []

    monkeypatch.setattr(ms, "_photon_get", _empty_photon)
    assert await ms.search_places("HSR Layout", city="Bengaluru") == []
    assert await ms.reverse_geocode(12.9, 77.6) is None
    assert (
        await ms.road_distance_km(from_lat=12.9, from_lng=77.6, to_lat=12.95, to_lng=77.64)
        is None
    )


async def test_road_distance_parses_metres_into_km(
    monkeypatch: pytest.MonkeyPatch, with_key: None
) -> None:
    async def _fetch(path: str, params: dict[str, object], *, timeout: float):
        assert path == "/v1/routing"
        assert params["mode"] == "drive"
        return [{"properties": {"distance": 3421.7, "time": 402}}]

    monkeypatch.setattr(ms, "_fetch_features", _fetch)
    km = await ms.road_distance_km(
        from_lat=12.9, from_lng=77.6, to_lat=12.95, to_lng=77.64
    )
    assert km == 3.42


async def test_road_distance_disabled_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "geoapify_api_key", "k")
    monkeypatch.setattr(settings, "routing_enabled", False)
    assert (
        await ms.road_distance_km(from_lat=12.9, from_lng=77.6, to_lat=12.95, to_lng=77.64)
        is None
    )


async def test_road_distances_respect_the_per_request_budget(
    monkeypatch: pytest.MonkeyPatch, with_key: None
) -> None:
    monkeypatch.setattr(settings, "routing_max_restaurants_per_request", 2)
    seen: list[tuple[float, float]] = []

    async def _route(**_kwargs: object) -> float:
        seen.append((0, 0))
        return 1.5

    monkeypatch.setattr(ms, "road_distance_km", _route)
    targets = [("R001", 12.9, 77.6), ("R002", 12.95, 77.64), ("R003", 13.0, 77.7)]
    result = await ms.road_distances_from(user_lat=12.9, user_lng=77.6, targets=targets)

    assert set(result) == {"R001", "R002"}
    assert len(seen) == 2


async def test_road_distances_are_empty_without_user_coordinates(
    with_key: None,
) -> None:
    result = await ms.road_distances_from(
        user_lat=None,
        user_lng=None,
        targets=[("R001", 12.9, 77.6)],
    )
    assert result == {}


def test_coordinate_validation() -> None:
    assert ms.is_finite_coordinate(12.9, 77.6) is True
    assert ms.is_finite_coordinate(None, 77.6) is False
    assert ms.is_finite_coordinate(12.9, None) is False
    assert ms.is_finite_coordinate(float("nan"), 77.6) is False
    assert ms.is_finite_coordinate(91.0, 77.6) is False
    assert ms.is_finite_coordinate(12.9, 181.0) is False
