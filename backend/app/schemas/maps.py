"""Schemas for the address-search and map-pin geocoding proxy endpoints."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PlaceOut(BaseModel):
    """One geocoder result for the address map picker."""

    label: str
    address_line: str = ""
    area: str = ""
    city: str = ""
    state: str = ""
    pincode: str = ""
    lat: float
    lng: float


class PlaceSearchResponse(BaseModel):
    results: list[PlaceOut] = Field(default_factory=list)
