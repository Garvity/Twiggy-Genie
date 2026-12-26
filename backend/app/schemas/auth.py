"""Authentication and MCP-token request/response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

DietLiteral = Literal["any", "veg", "jain", "eggetarian", "nonveg"]


class FirebaseExchangeRequest(BaseModel):
    """Client submits a Firebase ID token to exchange for a backend HS256 JWT."""

    id_token: str = Field(min_length=1)


class TokenResponse(BaseModel):
    token: str
    token_type: str = "bearer"
    user_id: uuid.UUID
    is_new_user: bool = False


class McpTokenResponse(BaseModel):
    """User-linked MCP bearer token response."""

    token: str
    token_type: str = "bearer"
    user_id: uuid.UUID
    expires_at: datetime
    expires_in_seconds: int
