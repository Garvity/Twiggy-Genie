"""Distance, city centroid, city alias normalization, and ETA calculations."""

from __future__ import annotations

import math
from dataclasses import dataclass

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


@dataclass(frozen=True, slots=True)
class RouteEstimate:
    """A routed road trip: provider distance plus its real driving duration."""

    distance_km: float
    duration_minutes: float


def estimate_eta_minutes(
    *,
    prep_minutes: int,
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float | None,
    user_lng: float | None,
    fallback_city: str | None = None,
    route: RouteEstimate | None = None,
    handling_buffer_minutes: int = 5,
    fallback_speed_kmh: float = 20.0,
) -> tuple[int, float | None]:
    """Compute (eta_minutes, straight_line_distance_km).

    ETA = dish preparation time + travel time + handling buffer.

    Travel time comes from the routing provider's own driving duration (`route`)
    when available. When routing is unavailable (no key, timeout, rate limit,
    quota) we fall back to the straight-line distance converted at a conservative
    urban speed, so browsing never fails. The returned distance is always the
    straight-line one, so a great-circle figure is never shown as a road distance.
    """
    coords = resolve_user_coords(lat=user_lat, lng=user_lng, city=fallback_city)
    straight_km: float | None = None
    if coords is not None:
        straight_km = round(
            haversine_km(restaurant_lat, restaurant_lng, coords[0], coords[1]), 2
        )

    if route is not None:
        travel_minutes = math.ceil(max(0.0, route.duration_minutes))
    elif straight_km is not None:
        travel_minutes = math.ceil(straight_km / fallback_speed_kmh * 60)
    else:
        travel_minutes = 0

    eta = prep_minutes + travel_minutes + max(0, handling_buffer_minutes)
    return eta, straight_km
