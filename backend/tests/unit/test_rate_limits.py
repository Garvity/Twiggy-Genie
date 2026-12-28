"""Unit tests for unified rate limiting, retry info, and 429 headers."""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.chat import _enforce_chat_rate_limit
from app.core.errors import AppError, register_exception_handlers
from app.core.rate_limit import (
    PerUserRateLimiter,
    enforce_rate_limit,
    parse_rate_limit,
    reset_memory_limiters,
)
from app.core.redis import reset_redis_client
from app.guardrails import ErrorCode


@pytest.fixture(autouse=True)
def _fresh_limiter_state() -> object:
    """Each test gets a clean in-memory budget and a loop-local Redis client."""
    reset_memory_limiters()
    reset_redis_client()
    yield
    reset_memory_limiters()
    reset_redis_client()


def test_parse_rate_limit_units() -> None:
    assert parse_rate_limit("5/minute") == (5, 60.0)
    assert parse_rate_limit("120/min") == (120, 60.0)
    assert parse_rate_limit("10/second") == (10, 1.0)
    assert parse_rate_limit("3/hour") == (3, 3600.0)
    assert parse_rate_limit("garbage") == (120, 60.0)


def test_memory_limiter_reports_retry_after_when_denied() -> None:
    limiter = PerUserRateLimiter(max_requests=2, window_seconds=10.0)
    assert limiter.check("u1", now=0.0) == (True, None)
    assert limiter.check("u1", now=1.0) == (True, None)
    allowed, retry_after = limiter.check("u1", now=2.0)
    assert allowed is False
    assert retry_after is not None
    assert 0 < retry_after <= 8.0
    # A different key has its own budget.
    assert limiter.check("u2", now=2.0) == (True, None)


async def test_enforce_rate_limit_reports_remaining_and_retry() -> None:
    reset_memory_limiters()
    key = f"twiggy:rl:test:fallback:{uuid.uuid4().hex}"
    first = await enforce_rate_limit(key, spec="2/minute")
    second = await enforce_rate_limit(key, spec="2/minute")
    third = await enforce_rate_limit(key, spec="2/minute")

    assert first.allowed is True and first.remaining == 1
    assert second.allowed is True and second.remaining == 0
    assert third.allowed is False
    assert third.retry_after_seconds is not None
    assert 0 < third.retry_after_seconds <= 60.0
    assert third.backend in ("redis", "memory")


def test_decision_headers_only_include_retry_after_when_limited() -> None:
    reset_memory_limiters()
    key = f"twiggy:rl:test:headers:{uuid.uuid4().hex}"
    limiter = PerUserRateLimiter(max_requests=1, window_seconds=30.0)
    limiter.check(key)

    from app.core.rate_limit import RateLimitDecision

    allowed = RateLimitDecision(
        allowed=True,
        limit=10,
        window_seconds=60.0,
        remaining=9,
        retry_after_seconds=None,
        backend="memory",
    )
    assert "Retry-After" not in allowed.headers()
    assert allowed.headers()["X-RateLimit-Limit"] == "10"
    assert allowed.headers()["X-RateLimit-Remaining"] == "9"

    denied = RateLimitDecision(
        allowed=False,
        limit=10,
        window_seconds=60.0,
        remaining=0,
        retry_after_seconds=12.4,
        backend="memory",
    )
    assert denied.headers()["Retry-After"] == "12"
    assert denied.headers()["X-RateLimit-Remaining"] == "0"


async def test_chat_and_suggestions_budgets_are_independent() -> None:
    reset_memory_limiters()
    user_id = f"user-independent-{uuid.uuid4().hex}"

    # Exhaust the chat budget (1/minute).
    first = await _enforce_chat_rate_limit("chat", user_id, "1/minute")
    assert first.allowed is True

    with pytest.raises(AppError) as limited:
        await _enforce_chat_rate_limit("chat", user_id, "1/minute")
    assert limited.value.code == ErrorCode.RATE_LIMITED.value
    assert limited.value.status_code == 429
    assert limited.value.details["scope"] == "account"
    assert limited.value.details["retry_after_seconds"] >= 1

    # Suggestions still have their own untouched budget for the same user.
    suggestion = await _enforce_chat_rate_limit("suggestions", user_id, "1/minute")
    assert suggestion.allowed is True


async def test_account_limit_is_keyed_by_user_not_thread() -> None:
    reset_memory_limiters()
    user_id = f"user-thread-independent-{uuid.uuid4().hex}"
    await _enforce_chat_rate_limit("chat", user_id, "1/minute")
    # A brand-new chat thread shares the same per-account budget.
    with pytest.raises(AppError):
        await _enforce_chat_rate_limit("chat", user_id, "1/minute")


def _app_with_error_route() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/limited")
    async def limited() -> dict[str, str]:
        raise AppError(
            ErrorCode.RATE_LIMITED.value,
            "Too many requests.",
            status_code=429,
            details={
                "scope": "account",
                "limit": 60,
                "window_seconds": 60,
                "remaining": 0,
                "retry_after_seconds": 42,
            },
        )

    return app


def test_rest_429_response_exposes_retry_after_and_rate_limit_headers() -> None:
    client = TestClient(_app_with_error_route())
    res = client.get("/limited")
    assert res.status_code == 429
    assert res.headers["Retry-After"] == "42"
    assert res.headers["X-RateLimit-Limit"] == "60"
    assert res.headers["X-RateLimit-Remaining"] == "0"
    body = res.json()
    assert body["error"]["code"] == "RATE_LIMITED"
    assert body["error"]["details"]["retry_after_seconds"] == 42


def test_429_without_known_retry_has_no_retry_after_header() -> None:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/limited-unknown")
    async def limited_unknown() -> dict[str, str]:
        raise AppError(
            ErrorCode.RATE_LIMITED.value,
            "Too many requests.",
            status_code=429,
            details={"scope": "account"},
        )

    res = TestClient(app).get("/limited-unknown")
    assert res.status_code == 429
    assert "retry-after" not in {k.lower() for k in res.headers}


async def test_mcp_rate_limited_error_carries_retry_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.rate_limit import RateLimitDecision
    from app.mcp_server import runtime

    monkeypatch.setattr(
        runtime,
        "get_access_token",
        lambda: SimpleNamespace(token="tok", subject="user-1", scopes=["user"], client_id="u1"),
    )

    async def _denied(_key: str, *, spec: object) -> RateLimitDecision:
        return RateLimitDecision(
            allowed=False,
            limit=120,
            window_seconds=60.0,
            remaining=0,
            retry_after_seconds=17.0,
            backend="memory",
        )

    monkeypatch.setattr(runtime, "enforce_rate_limit", _denied)

    with pytest.raises(Exception) as exc_info:
        await runtime.run_for_current_user("search_restaurants", lambda *_a: None)  # type: ignore[arg-type]

    payload = json.loads(str(exc_info.value))
    assert payload["error"]["code"] == ErrorCode.RATE_LIMITED.value
    assert payload["error"]["details"]["retry_after_seconds"] == 17
    assert payload["error"]["details"]["limit"] == 120
    assert payload["error"]["details"]["window_seconds"] == 60
