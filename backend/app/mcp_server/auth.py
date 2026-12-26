"""JWT TokenVerifier for the Twiggy Genie MCP server."""

from __future__ import annotations

from mcp.server.auth.provider import AccessToken, TokenVerifier

from app.core.errors import AppError
from app.core.security import decode_access_token
from app.core.telemetry import start_span


class JWTBearerVerifier(TokenVerifier):
    """Verify backend HS256 JWTs for registered users (`user` and `mcp` kinds)."""

    async def verify_token(self, token: str) -> AccessToken | None:
        with start_span("mcp.auth.verify_token") as span:
            try:
                payload = decode_access_token(token)
            except AppError as exc:
                span.set_attribute("auth.outcome", "rejected")
                span.set_attribute("twiggy.error.code", exc.code)
                return None

            if payload.kind not in ("user", "mcp"):
                span.set_attribute("auth.outcome", "rejected_kind")
                return None

            span.set_attribute("auth.outcome", "accepted")
            span.set_attribute("auth.token_kind", payload.kind)
            span.set_attribute("user.id", str(payload.user_id))
            return AccessToken(
                token=token,
                client_id=str(payload.user_id),
                scopes=[payload.kind],
                expires_at=payload.exp,
                subject=str(payload.user_id),
                claims={"user_id": str(payload.user_id), "kind": payload.kind},
            )
