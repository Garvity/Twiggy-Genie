"""Unit tests for city aliases, haversine distance, and ETA calculation."""

import pytest

from app.services.geo import (
    CITY_CENTROIDS,
    city_centroid,
    estimate_eta_minutes,
    haversine_km,
    normalize_city,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Bangalore", "Bengaluru"),
        ("BLR", "Bengaluru"),
        ("bombay", "Mumbai"),
        ("New Delhi", "Delhi"),
        ("madras", "Chennai"),
        ("poona", "Pune"),
        ("Hyderabad", "Hyderabad"),
        ("  ", None),
        (None, None),
    ],
)
def test_normalize_city(raw: str | None, expected: str | None) -> None:
    assert normalize_city(raw) == expected


def test_city_centroid_supports_aliases() -> None:
    assert city_centroid("Bangalore") == CITY_CENTROIDS["Bengaluru"]
    assert city_centroid("Unknown City") is None


def test_haversine_zero_and_known_distance() -> None:
    lat, lng = CITY_CENTROIDS["Bengaluru"]
    assert haversine_km(lat, lng, lat, lng) == pytest.approx(0.0, abs=1e-6)
    # Bengaluru to Chennai is roughly ~290 km straight-line
    clat, clng = CITY_CENTROIDS["Chennai"]
    dist = haversine_km(lat, lng, clat, clng)
    assert 280 <= dist <= 300


def test_estimate_eta_with_explicit_coords_and_fallback() -> None:
    lat, lng = CITY_CENTROIDS["Bengaluru"]
    # Zero distance -> prep + base travel (5)
    eta, dist = estimate_eta_minutes(
        prep_minutes=15,
        restaurant_lat=lat,
        restaurant_lng=lng,
        user_lat=lat,
        user_lng=lng,
    )
    assert eta == 20
    assert dist == 0.0

    # No user coords and unknown city -> prep + base travel, distance None
    eta_unknown, dist_unknown = estimate_eta_minutes(
        prep_minutes=18,
        restaurant_lat=lat,
        restaurant_lng=lng,
        user_lat=None,
        user_lng=None,
        fallback_city="Atlantis",
    )
    assert eta_unknown == 23
    assert dist_unknown is None

    # Fallback city centroid works for aliases
    eta_alias, dist_alias = estimate_eta_minutes(
        prep_minutes=10,
        restaurant_lat=lat + 0.01,
        restaurant_lng=lng,
        user_lat=None,
        user_lng=None,
        fallback_city="Bangalore",
    )
    assert dist_alias is not None and dist_alias > 0
    assert eta_alias > 15
