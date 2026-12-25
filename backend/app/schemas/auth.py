"""Authentication and eval-token request/response schemas."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DietLiteral = Literal["any", "veg", "jain", "eggetarian", "nonveg"]


class FirebaseExchangeRequest(BaseModel):
    """Client submits a Firebase ID token to exchange for a backend HS256 JWT."""

    id_token: str = Field(min_length=1)


class TokenResponse(BaseModel):
    token: str
    token_type: str = "bearer"
    user_id: uuid.UUID
    is_new_user: bool = False


class EvalTokenRequest(BaseModel):
    """Matches the required POST /api/eval/token contract."""

    model_config = ConfigDict(extra="ignore")

    diet: DietLiteral = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = Field(default=500, ge=0)
    address: str | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    name: str | None = None


class EvalTokenResponse(BaseModel):
    """Strictly returns {"token": "..."} per brief contract."""

    token: str
