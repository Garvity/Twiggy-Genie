"""Backend JWT creation and verification shared by REST and /mcp."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from jwt import InvalidTokenError

from app.core.config import settings
from app.core.errors import AppError

TokenKind = Literal["user", "mcp"]
ALGORITHM = "HS256"


@dataclass(frozen=True, slots=True)
class TokenPayload:
    user_id: uuid.UUID
    kind: TokenKind
    exp: int
    iat: int
    jti: str | None = None


def create_access_token(
    user_id: uuid.UUID,
    *,
    kind: TokenKind = "user",
    ttl_seconds: int | None = None,
) -> str:
    """Create a signed HS256 JWT scoped to a registered user or MCP access."""
    now = datetime.now(tz=UTC)
    if ttl_seconds is None:
        ttl_seconds = (
            settings.mcp_token_ttl_seconds if kind == "mcp" else settings.jwt_ttl_seconds
        )
    exp = now + timedelta(seconds=ttl_seconds)
    payload: dict[str, str | int] = {
        "sub": str(user_id),
        "kind": kind,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    if kind == "mcp":
        payload["jti"] = str(uuid.uuid4())
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_access_token(token: str) -> TokenPayload:
    """Verify and decode a backend JWT. Raises AppError(401) on any failure."""
    if not token:
        raise AppError("UNAUTHORIZED", "Missing bearer token.", status_code=401)

    try:
        raw = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[ALGORITHM],
            options={"require": ["sub", "kind", "exp", "iat"]},
        )
    except InvalidTokenError as exc:
        raise AppError("UNAUTHORIZED", "Invalid or expired token.", status_code=401) from exc

    kind = raw.get("kind")
    if kind not in ("user", "mcp"):
        raise AppError("UNAUTHORIZED", "Invalid token kind.", status_code=401)

    try:
        user_id = uuid.UUID(str(raw["sub"]))
    except ValueError as exc:
        raise AppError("UNAUTHORIZED", "Invalid token subject.", status_code=401) from exc

    jti_raw = raw.get("jti")
    return TokenPayload(
        user_id=user_id,
        kind=kind,
        exp=int(raw["exp"]),
        iat=int(raw["iat"]),
        jti=str(jti_raw) if jti_raw is not None else None,
    )
