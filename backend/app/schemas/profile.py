"""User profile read and partial-update schemas (REST speaks paise)."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.auth import DietLiteral


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str | None = None
    name: str
    city: str
    address: str | None = None
    lat: float | None = None
    lng: float | None = None
    diet: DietLiteral
    allergens: list[str]
    default_budget_paise: int
    is_eval: bool
    profile_complete: bool = True
    missing_profile_fields: list[str] = Field(default_factory=list)


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    city: str | None = Field(default=None, min_length=1, max_length=60)
    address: str | None = Field(default=None, max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    diet: DietLiteral | None = None
    allergens: list[str] | None = None
    default_budget_paise: int | None = Field(default=None, ge=0)
