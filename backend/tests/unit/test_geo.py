"""Unit tests for city aliases, haversine distance, and ETA calculation."""

import math

import pytest

from app.services.geo import (
    CITY_CENTROIDS,
    RouteEstimate,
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


def test_routed_duration_drives_the_eta() -> None:
    lat, lng = CITY_CENTROIDS["Bengaluru"]
    route = RouteEstimate(distance_km=4.0, duration_minutes=11.4)

    eta, straight_km = estimate_eta_minutes(
        prep_minutes=12,
        restaurant_lat=lat + 0.01,
        restaurant_lng=lng,
        user_lat=lat,
        user_lng=lng,
        route=route,
        handling_buffer_minutes=5,
    )
    # prep 12 + routed 11.4 -> 12 + handling buffer 5
    assert eta == 12 + 12 + 5
    # The reported distance is still straight-line, never the routed 4.0 km.
    assert straight_km is not None and straight_km < 4.0


def test_handling_buffer_is_configurable() -> None:
    lat, lng = CITY_CENTROIDS["Bengaluru"]
    route = RouteEstimate(distance_km=4.0, duration_minutes=10.0)

    buffered, _ = estimate_eta_minutes(
        prep_minutes=12,
        restaurant_lat=lat,
        restaurant_lng=lng,
        user_lat=lat,
        user_lng=lng,
        route=route,
        handling_buffer_minutes=5,
    )
    unbuffered, _ = estimate_eta_minutes(
        prep_minutes=12,
        restaurant_lat=lat,
        restaurant_lng=lng,
        user_lat=lat,
        user_lng=lng,
        route=route,
        handling_buffer_minutes=0,
    )
    assert buffered - unbuffered == 5


def test_falls_back_to_straight_line_speed_when_routing_is_unavailable() -> None:
    lat, lng = CITY_CENTROIDS["Bengaluru"]
    eta, straight_km = estimate_eta_minutes(
        prep_minutes=10,
        restaurant_lat=lat + 0.01,
        restaurant_lng=lng,
        user_lat=lat,
        user_lng=lng,
        route=None,
        handling_buffer_minutes=5,
        fallback_speed_kmh=20.0,
    )
    assert straight_km is not None and straight_km > 0
    expected_travel = math.ceil(straight_km / 20.0 * 60)
    assert eta == 10 + expected_travel + 5


def test_eta_without_any_known_location_is_prep_plus_buffer_only() -> None:
    eta, dist = estimate_eta_minutes(
        prep_minutes=10,
        restaurant_lat=12.9,
        restaurant_lng=77.5,
        user_lat=None,
        user_lng=None,
        fallback_city="Nowhere",
        handling_buffer_minutes=5,
    )
    assert eta == 15
    assert dist is None


def test_routed_duration_beats_the_fallback_estimate() -> None:
    lat, lng = CITY_CENTROIDS["Bengaluru"]
    routed, _ = estimate_eta_minutes(
        prep_minutes=12,
        restaurant_lat=lat + 0.01,
        restaurant_lng=lng,
        user_lat=lat,
        user_lng=lng,
        route=RouteEstimate(distance_km=4.0, duration_minutes=30.0),
    )
    fallback, _ = estimate_eta_minutes(
        prep_minutes=12,
        restaurant_lat=lat + 0.01,
        restaurant_lng=lng,
        user_lat=lat,
        user_lng=lng,
        route=None,
    )
    assert routed > fallback
