"""Saved delivery address book request and response schemas."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AddressLabel = Literal["Home", "Work", "Other"]


class AddressCreate(BaseModel):
    label: AddressLabel = "Home"
    flat_no: str = Field(min_length=1, max_length=120)
    building: str = Field(default="", max_length=160)
    street: str = Field(default="", max_length=200)
    area: str = Field(min_length=1, max_length=160)
    landmark: str = Field(default="", max_length=200)
    pincode: str = Field(default="", max_length=12)
    city: str = Field(min_length=1, max_length=60)
    phone: str = Field(min_length=5, max_length=30)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    is_default: bool = False


class AddressUpdate(BaseModel):
    label: AddressLabel | None = None
    flat_no: str | None = Field(default=None, min_length=1, max_length=120)
    building: str | None = Field(default=None, max_length=160)
    street: str | None = Field(default=None, max_length=200)
    area: str | None = Field(default=None, min_length=1, max_length=160)
    landmark: str | None = Field(default=None, max_length=200)
    pincode: str | None = Field(default=None, max_length=12)
    city: str | None = Field(default=None, min_length=1, max_length=60)
    phone: str | None = Field(default=None, min_length=5, max_length=30)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    is_default: bool | None = None


class AddressOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    label: str
    flat_no: str
    building: str
    street: str
    area: str
    landmark: str
    pincode: str
    city: str
    phone: str
    lat: float | None = None
    lng: float | None = None
    is_default: bool
    display_address: str
    # Derived from the city; there is no separate state column to migrate.
    state: str = ""
