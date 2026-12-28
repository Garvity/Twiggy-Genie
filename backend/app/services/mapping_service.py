"""Geocoding, reverse geocoding and road-distance lookup via Geoapify.

Everything here is *fail-open*: a missing key, a timeout, a rate limit or a malformed
response returns an empty result / ``None`` instead of raising, so browsing, cart and
order placement never depend on a third-party map provider being reachable.

The API key lives on the backend only; the browser receives map tiles through a
separate, origin-restricted public key.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import time
from dataclasses import dataclass

import httpx

from app.core.config import settings
from app.core.redis import cache_get_json, cache_set_json
from app.services.geo import city_centroid, normalize_city, resolve_user_coords

logger = logging.getLogger(__name__)

# Geoapify returns at most this many results per autocomplete request.
_MAX_SEARCH_LIMIT = 10

# Key-free fallback geocoder (Photon / OSM). Used when no Geoapify key is configured.
_PHOTON_BASE_URL = "https://photon.komoot.io"
_PHOTON_USER_AGENT = "TwiggyGenie/1.0 (+https://github.com/Garvity/Twiggy-Genie)"
# Photon asks callers to be gentle; serialise and space out real requests.
_PHOTON_MIN_INTERVAL_SECONDS = 0.25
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


def geocoding_provider() -> str | None:
    """Which geocoder will be used: Geoapify when keyed, else the Photon fallback."""
    if settings.geoapify_api_key.strip():
        return "geoapify"
    if settings.geocoder_fallback_enabled:
        return "photon"
    return None


def is_geocoding_configured() -> bool:
    """True when search/reverse-geocoding can be attempted at all."""
    return geocoding_provider() is not None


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



# ---------------------------------------------------------------------------
# Photon (key-free OSM geocoder) — used when no Geoapify key is configured.
# ---------------------------------------------------------------------------
_photon_lock = asyncio.Lock()
_photon_last_call = 0.0


async def _photon_get(path: str, params: dict[str, str | int | float]) -> list[dict[str, object]]:
    """Call Photon politely (serialised, spaced out, identified) and return features."""
    global _photon_last_call
    url = f"{_PHOTON_BASE_URL}{path}"
    async with _photon_lock:
        wait = _PHOTON_MIN_INTERVAL_SECONDS - (time.monotonic() - _photon_last_call)
        if wait > 0:
            await asyncio.sleep(wait)
        _photon_last_call = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=settings.geocode_timeout_seconds) as client:
                response = await client.get(
                    url,
                    params=params,
                    headers={"User-Agent": _PHOTON_USER_AGENT},
                )
            if response.status_code != 200:
                logger.warning(
                    "photon_request_failed path=%s status=%s", path, response.status_code
                )
                return []
            payload = response.json()
        except Exception:
            logger.warning("photon_request_error path=%s", path)
            return []
    features = payload.get("features") if isinstance(payload, dict) else None
    if not isinstance(features, list):
        return []
    return [f for f in features if isinstance(f, dict)]


def _parse_photon_feature(feature: dict[str, object]) -> PlaceResult | None:
    geometry = feature.get("geometry")
    props = feature.get("properties")
    if not isinstance(geometry, dict) or not isinstance(props, dict):
        return None
    coords = geometry.get("coordinates")
    if not isinstance(coords, list) or len(coords) < 2:
        return None
    lng = _as_float(coords[0])
    lat = _as_float(coords[1])
    if lat is None or lng is None:
        return None

    name = str(props.get("name") or "").strip()
    street = str(props.get("street") or "").strip()
    house = str(props.get("housenumber") or "").strip()
    locality = str(props.get("locality") or "").strip()
    district = str(props.get("district") or "").strip()
    city = str(props.get("city") or props.get("county") or "").strip()
    state = str(props.get("state") or "").strip()
    pincode = str(props.get("postcode") or "").strip()

    address_line = " ".join(p for p in (house, street) if p).strip()
    area = locality or district or name
    label = ", ".join(dict.fromkeys(p for p in (name, address_line, area, city) if p))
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


async def _photon_search(
    text: str, *, city: str | None, limit: int
) -> list[PlaceResult]:
    params: dict[str, str | int | float] = {"q": text, "limit": limit, "lang": "en"}
    centroid = city_centroid(city) if city else None
    if centroid is not None:
        params["lat"] = centroid[0]
        params["lon"] = centroid[1]
    features = await _photon_get("/api/", params)
    results = [p for p in (_parse_photon_feature(f) for f in features) if p is not None]
    if centroid is not None:
        # Keep results from the user's country first when the provider ignores the bias.
        in_country = [f for f in features if _photon_country(f) == "IN"]
        if in_country:
            filtered = [
                p for p in (_parse_photon_feature(f) for f in in_country) if p is not None
            ]
            if filtered:
                results = filtered
    return results


def _photon_country(feature: dict[str, object]) -> str:
    props = feature.get("properties")
    if not isinstance(props, dict):
        return ""
    return str(props.get("countrycode") or "").upper()


async def _photon_reverse(lat: float, lng: float) -> PlaceResult | None:
    features = await _photon_get(
        "/reverse", {"lat": lat, "lon": lng, "limit": 1, "lang": "en"}
    )
    for feature in features:
        place = _parse_photon_feature(feature)
        if place is not None:
            return place
    return None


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

    if geocoding_provider() == "photon":
        results = await _photon_search(text, city=canonical_city, limit=bounded)
    else:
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

    place: PlaceResult | None = None
    if geocoding_provider() == "photon":
        place = await _photon_reverse(lat, lng)
    else:
        features = await _fetch_features(
            "/v1/geocode/reverse",
            {"lat": lat, "lon": lng, "lang": "en"},
            timeout=settings.geocode_timeout_seconds,
        )
        for feature in features:
            place = _parse_place(feature)
            if place is not None:
                break
    if place is not None:
        await cache_set_json(
            cache_key,
            place.as_dict(),
            ttl_seconds=settings.geocode_cache_ttl_seconds,
        )
    return place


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
