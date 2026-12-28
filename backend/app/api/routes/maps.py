"""Backend proxy for address search and reverse geocoding (Geoapify).

The browser never sees the Geoapify server key: it only renders map tiles with an
origin-restricted public key. Both endpoints fail soft — an unavailable provider
returns an empty result set rather than an error, so the address form still works
with manual entry.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import get_current_user
from app.core.limiter import limiter
from app.models import User
from app.schemas.maps import PlaceOut, PlaceSearchResponse
from app.services.mapping_service import PlaceResult, reverse_geocode, search_places

router = APIRouter(prefix="/api/maps", tags=["maps"])


def _to_place_out(place: PlaceResult) -> PlaceOut:
    """Map the service dataclass onto the response schema explicitly."""
    return PlaceOut(
        label=place.label,
        address_line=place.address_line,
        area=place.area,
        city=place.city,
        state=place.state,
        pincode=place.pincode,
        lat=place.lat,
        lng=place.lng,
    )


@router.get("/search", response_model=PlaceSearchResponse)
@limiter.limit("60/minute")
async def search_address(
    request: Request,
    _current_user: Annotated[User, Depends(get_current_user)],
    q: str = Query(min_length=3, max_length=160, description="Address or locality text"),
    city: str | None = Query(default=None, max_length=60),
    limit: int = Query(default=5, ge=1, le=10),
) -> PlaceSearchResponse:
    """Autocomplete an address/locality, biased towards the user's city."""
    del request
    places = await search_places(q, city=city, limit=limit)
    return PlaceSearchResponse(results=[_to_place_out(p) for p in places])


@router.get("/reverse", response_model=PlaceOut | None)
@limiter.limit("60/minute")
async def reverse_lookup(
    request: Request,
    _current_user: Annotated[User, Depends(get_current_user)],
    lat: float = Query(ge=-90, le=90),
    lng: float = Query(ge=-180, le=180),
) -> PlaceOut | None:
    """Resolve dropped map coordinates to a readable address (None when unknown)."""
    del request
    place = await reverse_geocode(lat, lng)
    return _to_place_out(place) if place is not None else None
