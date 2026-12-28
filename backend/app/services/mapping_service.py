"""Geocoding, reverse geocoding and road-distance lookup via Geoapify.

Everything here is *fail-open*: a missing key, a timeout, a rate limit or a malformed
response returns an empty result / ``None`` instead of raising, so browsing, cart and
order placement never depend on a third-party map provider being reachable.

The API key lives on the backend only; the browser receives map tiles through a
separate, origin-restricted public key.
"""

from __future__ import annotations

import hashlib
import logging
import math
from dataclasses import dataclass

import httpx

from app.core.config import settings
from app.core.redis import cache_get_json, cache_set_json
from app.services.geo import city_centroid, normalize_city, resolve_user_coords

logger = logging.getLogger(__name__)

# Geoapify returns at most this many results per autocomplete request.
_MAX_SEARCH_LIMIT = 10
# Road distances are cached per ~11 m grid cell pair so identical lookups collapse.
_COORD_PRECISION = 4


@dataclass(frozen=True, slots=True)
class PlaceResult:
    """One geocoder hit, shape-stable for the frontend map picker."""

    label: str
    address_line: str
    area: str
    city: str
    state: str
    pincode: str
    lat: float
    lng: float

    def as_dict(self) -> dict[str, object]:
        return {
            "label": self.label,
            "address_line": self.address_line,
            "area": self.area,
            "city": self.city,
            "state": self.state,
            "pincode": self.pincode,
            "lat": self.lat,
            "lng": self.lng,
        }


def is_geocoding_configured() -> bool:
    """True when a backend Geoapify key is available for search/reverse lookups."""
    return bool(settings.geoapify_api_key.strip())


def is_routing_configured() -> bool:
    """True when road-distance lookups can be attempted."""
    return bool(settings.geoapify_api_key.strip()) and settings.routing_enabled


def _round_coord(value: float) -> float:
    return round(value, _COORD_PRECISION)


def _cache_key(prefix: str, *parts: object) -> str:
    digest = hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()
    return f"twiggy:geo:{prefix}:{digest}"


def _as_float(value: object) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _parse_place(props: dict[str, object]) -> PlaceResult | None:
    lat = _as_float(props.get("lat"))
    lng = _as_float(props.get("lon"))
    if lat is None or lng is None:
        return None
    formatted = str(props.get("formatted") or "").strip()
    line1 = str(props.get("address_line1") or "").strip()
    line2 = str(props.get("address_line2") or "").strip()
    address_line = ", ".join(p for p in (line1, line2) if p) or formatted
    area = str(
        props.get("suburb") or props.get("district") or props.get("neighbourhood") or ""
    ).strip()
    city = str(props.get("city") or props.get("town") or props.get("village") or "").strip()
    state = str(props.get("state") or "").strip()
    pincode = str(props.get("postcode") or "").strip()
    label = formatted or address_line or area or city
    if not label:
        return None
    return PlaceResult(
        label=label,
        address_line=address_line,
        area=area,
        city=city,
        state=state,
        pincode=pincode,
        lat=lat,
        lng=lng,
    )


async def _fetch_features(
    path: str,
    params: dict[str, str | int | float],
    *,
    timeout: float,
) -> list[dict[str, object]]:
    """Call Geoapify and return GeoJSON features; never raises."""
    url = f"{settings.geoapify_base_url.rstrip('/')}{path}"
    query: dict[str, str | int | float] = {
        **params,
        "format": "json",
        "apiKey": settings.geoapify_api_key.strip(),
    }
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url, params=query)
        if response.status_code != 200:
            logger.warning(
                "geoapify_request_failed path=%s status=%s", path, response.status_code
            )
            return []
        payload = response.json()
    except Exception:
        # Timeouts, DNS failures and rate limits must never break the request path.
        logger.warning("geoapify_request_error path=%s", path)
        return []
    features = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(features, list):
        return []
    return [f for f in features if isinstance(f, dict)]


async def search_places(
    query: str,
    *,
    city: str | None = None,
    limit: int = 5,
) -> list[PlaceResult]:
    """Autocomplete an address/locality, biased to the user's city."""
    text = query.strip()
    if len(text) < 3 or not is_geocoding_configured():
        return []

    bounded = max(1, min(limit, _MAX_SEARCH_LIMIT))
    canonical_city = normalize_city(city)
    cache_key = _cache_key("search", text.lower(), canonical_city or "", bounded)
    cached = await cache_get_json(cache_key)
    if isinstance(cached, list):
        return [PlaceResult(**item) for item in cached if isinstance(item, dict)]

    params: dict[str, str | int | float] = {
        "text": text,
        "limit": bounded,
        "filter": "countrycode:in",
        "lang": "en",
    }
    centroid = city_centroid(canonical_city) if canonical_city else None
    if centroid is not None:
        # Geoapify expects `lon,lat` order for proximity bias.
        params["bias"] = f"proximity:{centroid[1]},{centroid[0]}"

    features = await _fetch_features(
        "/v1/geocode/autocomplete",
        params,
        timeout=settings.geocode_timeout_seconds,
    )
    results = [p for p in (_parse_place(f) for f in features) if p is not None]
    if results:
        await cache_set_json(
            cache_key,
            [r.as_dict() for r in results],
            ttl_seconds=settings.geocode_cache_ttl_seconds,
        )
    return results


async def reverse_geocode(lat: float, lng: float) -> PlaceResult | None:
    """Resolve a dropped map pin back to a readable address."""
    if not is_geocoding_configured():
        return None
    cache_key = _cache_key("reverse", _round_coord(lat), _round_coord(lng))
    cached = await cache_get_json(cache_key)
    if isinstance(cached, dict):
        try:
            return PlaceResult(**cached)
        except TypeError:
            return None

    features = await _fetch_features(
        "/v1/geocode/reverse",
        {"lat": lat, "lon": lng, "lang": "en"},
        timeout=settings.geocode_timeout_seconds,
    )
    for feature in features:
        place = _parse_place(feature)
        if place is not None:
            await cache_set_json(
                cache_key,
                place.as_dict(),
                ttl_seconds=settings.geocode_cache_ttl_seconds,
            )
            return place
    return None


async def road_distance_km(
    *,
    from_lat: float,
    from_lng: float,
    to_lat: float,
    to_lng: float,
) -> float | None:
    """Driving distance in km, or None when routing is unavailable/disabled."""
    if not is_routing_configured():
        return None

    cache_key = _cache_key(
        "route",
        _round_coord(from_lat),
        _round_coord(from_lng),
        _round_coord(to_lat),
        _round_coord(to_lng),
    )
    cached = await cache_get_json(cache_key)
    if isinstance(cached, dict) and isinstance(cached.get("distance_km"), (int, float)):
        return float(cached["distance_km"])

    features = await _fetch_features(
        "/v1/routing",
        {
            "waypoints": f"{from_lat},{from_lng}|{to_lat},{to_lng}",
            "mode": "drive",
            "type": "short",
        },
        timeout=settings.routing_timeout_seconds,
    )
    for feature in features:
        props = feature.get("properties")
        if not isinstance(props, dict):
            continue
        metres = props.get("distance")
        if isinstance(metres, (int, float)) and metres >= 0:
            distance_km = round(float(metres) / 1000.0, 2)
            await cache_set_json(
                cache_key,
                {"distance_km": distance_km},
                ttl_seconds=settings.routing_cache_ttl_seconds,
            )
            return distance_km
    return None


async def road_distances_from(
    *,
    user_lat: float | None,
    user_lng: float | None,
    targets: list[tuple[str, float, float]],
) -> dict[str, float]:
    """Road distance for several restaurants, bounded and fail-open.

    Returns ``{restaurant_id: km}`` for the targets that resolved. Targets beyond
    ``routing_max_restaurants_per_request`` are skipped so one page render cannot
    burn the provider quota.
    """
    if user_lat is None or user_lng is None or not is_routing_configured():
        return {}

    budget = max(0, settings.routing_max_restaurants_per_request)
    results: dict[str, float] = {}
    for restaurant_id, lat, lng in targets[:budget]:
        distance = await road_distance_km(
            from_lat=user_lat,
            from_lng=user_lng,
            to_lat=lat,
            to_lng=lng,
        )
        if distance is not None:
            results[restaurant_id] = distance
    return results


async def road_distance_between_user_and(
    *,
    user_lat: float | None,
    user_lng: float | None,
    user_city: str | None,
    restaurant_lat: float,
    restaurant_lng: float,
) -> float | None:
    """Driving distance from the user's effective location to one restaurant."""
    coords = resolve_user_coords(lat=user_lat, lng=user_lng, city=user_city)
    if coords is None:
        return None
    return await road_distance_km(
        from_lat=coords[0],
        from_lng=coords[1],
        to_lat=restaurant_lat,
        to_lng=restaurant_lng,
    )


def is_finite_coordinate(lat: float | None, lng: float | None) -> bool:
    """Reject NaN/inf and out-of-range coordinates before persisting them."""
    if lat is None or lng is None:
        return False
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return False
    return -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0
