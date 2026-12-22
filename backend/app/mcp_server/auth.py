"""JWT TokenVerifier for the Twiggy Genie MCP server."""

from __future__ import annotations

from mcp.server.auth.provider import AccessToken, TokenVerifier

from app.core.errors import AppError
from app.core.security import decode_access_token


class JWTBearerVerifier(TokenVerifier):
    """Verify backend HS256 JWTs (user and eval kinds share one token format)."""

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            payload = decode_access_token(token)
        except AppError:
            return None

        return AccessToken(
            token=token,
            client_id=str(payload.user_id),
            scopes=[payload.kind],
            expires_at=payload.exp,
            subject=str(payload.user_id),
            claims={"user_id": str(payload.user_id), "kind": payload.kind},
        )
