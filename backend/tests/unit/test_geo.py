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


def test_road_distance_replaces_only_the_travel_component() -> None:
    lat, lng = CITY_CENTROIDS["Bengaluru"]

    eta_straight, straight_km = estimate_eta_minutes(
        prep_minutes=12,
        restaurant_lat=lat + 0.01,
        restaurant_lng=lng,
        user_lat=lat,
        user_lng=lng,
        travel_base_min=5,
        travel_min_per_km=3,
    )
    eta_road, road_reported = estimate_eta_minutes(
        prep_minutes=12,
        restaurant_lat=lat + 0.01,
        restaurant_lng=lng,
        user_lat=lat,
        user_lng=lng,
        travel_base_min=5,
        travel_min_per_km=3,
        road_distance_km=4.0,
    )
    # The routed distance drives the ETA, but the returned distance stays straight-line.
    assert eta_road == 12 + 5 + 12  # 4.0 km * 3 min/km
    assert road_reported == straight_km
    assert road_reported is not None and road_reported < 4.0
    assert eta_road > eta_straight


def test_road_distance_is_ignored_when_no_user_location_is_known() -> None:
    eta, dist = estimate_eta_minutes(
        prep_minutes=10,
        restaurant_lat=12.9,
        restaurant_lng=77.5,
        user_lat=None,
        user_lng=None,
        fallback_city="Nowhere",
    )
    assert eta == 15
    assert dist is None
