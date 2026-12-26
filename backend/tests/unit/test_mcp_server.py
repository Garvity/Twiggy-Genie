"""Unit tests for MCP tool registration, JWT verifier, rate limiter, and /mcp auth."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import ALGORITHM, create_access_token
from app.main import app
from app.mcp_server.auth import JWTBearerVerifier
from app.mcp_server.limits import PerUserRateLimiter, parse_rate_limit
from app.mcp_server.server import EXPECTED_TOOL_NAMES, mcp_server


async def test_mcp_exposes_expected_tools_including_clear_cart() -> None:
    tools = await mcp_server.list_tools()
    names = {tool.name for tool in tools}
    assert len(tools) == 9
    assert names == EXPECTED_TOOL_NAMES
    assert "clear_cart" in names


async def test_jwt_bearer_verifier_accepts_user_and_mcp_and_rejects_bad() -> None:
    verifier = JWTBearerVerifier()
    uid = uuid.uuid4()
    mcp_token = create_access_token(uid, kind="mcp")
    user_token = create_access_token(uid, kind="user")

    mcp_access = await verifier.verify_token(mcp_token)
    assert mcp_access is not None
    assert mcp_access.client_id == str(uid)
    assert mcp_access.scopes == ["mcp"]

    user_access = await verifier.verify_token(user_token)
    assert user_access is not None
    assert user_access.client_id == str(uid)
    assert user_access.scopes == ["user"]

    now = datetime.now(tz=UTC)
    legacy_eval = jwt.encode(
        {
            "sub": str(uid),
            "kind": "eval",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        settings.jwt_secret,
        algorithm=ALGORITHM,
    )
    assert await verifier.verify_token(legacy_eval) is None
    assert await verifier.verify_token("not-a-jwt") is None
    expired = create_access_token(uid, kind="mcp", ttl_seconds=-10)
    assert await verifier.verify_token(expired) is None


def test_per_user_rate_limiter() -> None:
    assert parse_rate_limit("5/minute") == (5, 60.0)
    limiter = PerUserRateLimiter(max_requests=2, window_seconds=10.0)
    assert limiter.allow("u1", now=0.0) is True
    assert limiter.allow("u1", now=1.0) is True
    assert limiter.allow("u1", now=2.0) is False
    assert limiter.allow("u2", now=2.0) is True
    assert limiter.allow("u1", now=11.0) is True


def test_mcp_endpoint_rejects_unauthenticated_request() -> None:
    with TestClient(app) as client:
        res = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        )
        assert res.status_code == 401
