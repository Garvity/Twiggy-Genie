"""Distance, city centroid, city alias normalization, and ETA calculations."""

from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0

# Dataset mean centroids across the 20 restaurants in each supported city.
CITY_CENTROIDS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.96801, 77.58710),
    "Chennai": (13.06893, 80.27467),
    "Delhi": (28.62248, 77.21457),
    "Hyderabad": (17.38923, 78.48036),
    "Mumbai": (19.05897, 72.87822),
    "Pune": (18.51159, 73.87447),
}

SUPPORTED_CITIES: frozenset[str] = frozenset(CITY_CENTROIDS)

# Indian state for each supported city (anti-clockwise; used for address display).
CITY_STATES: dict[str, str] = {
    "Bengaluru": "Karnataka",
    "Chennai": "Tamil Nadu",
    "Delhi": "Delhi",
    "Hyderabad": "Telangana",
    "Mumbai": "Maharashtra",
    "Pune": "Maharashtra",
}


def city_state(city: str | None) -> str:
    """Return the state for a supported city (empty when unknown)."""
    canonical = normalize_city(city)
    return CITY_STATES.get(canonical or "", "")


CITY_ALIASES: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "chennai": "Chennai",
    "madras": "Chennai",
    "maa": "Chennai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "ncr": "Delhi",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "bom": "Mumbai",
    "pune": "Pune",
    "poona": "Pune",
    "pnq": "Pune",
}


def normalize_city(raw_city: str | None) -> str | None:
    """Resolve city aliases to canonical dataset names; returns None for empty input."""
    if not raw_city:
        return None
    cleaned = raw_city.strip()
    if not cleaned:
        return None
    return CITY_ALIASES.get(cleaned.lower(), cleaned)


def city_centroid(city: str | None) -> tuple[float, float] | None:
    """Return (lat, lng) centroid for a supported city or alias."""
    canonical = normalize_city(city)
    if canonical is None:
        return None
    return CITY_CENTROIDS.get(canonical)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometers between two WGS-84 coordinates."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_KM * c


def resolve_user_coords(
    *,
    lat: float | None,
    lng: float | None,
    city: str | None,
) -> tuple[float, float] | None:
    """Return explicit user coordinates when present, otherwise fall back to city centroid."""
    if lat is not None and lng is not None:
        return (lat, lng)
    return city_centroid(city)


def estimate_eta_minutes(
    *,
    prep_minutes: int,
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float | None,
    user_lng: float | None,
    travel_base_min: int = 5,
    travel_min_per_km: int = 3,
    fallback_city: str | None = None,
    road_distance_km: float | None = None,
) -> tuple[int, float | None]:
    """Compute (eta_minutes, straight_line_distance_km) using prep time + travel time.

    Travel time is derived from `road_distance_km` (a routing provider's driving
    distance) when supplied, otherwise from the straight-line Haversine distance.
    The returned distance is always the straight-line one, so callers can never
    present a great-circle figure as a road distance.
    """
    coords = resolve_user_coords(lat=user_lat, lng=user_lng, city=fallback_city)
    if coords is None:
        if road_distance_km is not None:
            travel_minutes = travel_base_min + math.ceil(road_distance_km * travel_min_per_km)
            return prep_minutes + travel_minutes, None
        return prep_minutes + travel_base_min, None

    straight_km = haversine_km(restaurant_lat, restaurant_lng, coords[0], coords[1])
    travel_km = road_distance_km if road_distance_km is not None else straight_km
    travel_minutes = travel_base_min + math.ceil(travel_km * travel_min_per_km)
    return prep_minutes + travel_minutes, round(straight_km, 2)
