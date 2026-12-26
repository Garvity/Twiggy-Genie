"""Shared lazy Upstash Redis async client with graceful degradation helpers."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from app.core.config import settings
from app.core.telemetry import record_external_call_metric

logger = logging.getLogger(__name__)

_redis_client: Any | None = None
_client_initialized = False


def is_redis_configured() -> bool:
    """Return True when both Upstash Redis REST credentials are configured."""
    return bool(
        settings.upstash_redis_rest_url.strip()
        and settings.upstash_redis_rest_token.strip()
    )


def get_redis_client() -> Any | None:
    """Return the lazily initialized singleton Upstash Redis async client, or None."""
    global _redis_client, _client_initialized
    if _client_initialized:
        return _redis_client

    _client_initialized = True
    if not is_redis_configured():
        _redis_client = None
        return None

    try:
        from upstash_redis.asyncio import Redis

        _redis_client = Redis(
            url=settings.upstash_redis_rest_url.strip(),
            token=settings.upstash_redis_rest_token.strip(),
        )
    except Exception:
        logger.warning("Failed to initialize Upstash Redis client; running without Redis.")
        _redis_client = None
    return _redis_client


def reset_redis_client() -> None:
    """Clear the cached client instance (used by unit tests and config reloads)."""
    global _redis_client, _client_initialized
    _redis_client = None
    _client_initialized = False


async def check_redis_connection() -> bool | None:
    """Ping Upstash Redis: True=connected, False=unreachable, None=not configured."""
    if not is_redis_configured():
        return None
    client = get_redis_client()
    if client is None:
        return False
    try:
        pong = await client.ping()
        return bool(pong)
    except Exception:
        logger.warning("Upstash Redis health ping failed.")
        return False


async def cache_get_json(key: str) -> Any | None:
    """Read and decode a JSON value from Upstash Redis; return None on miss or error."""
    client = get_redis_client()
    if client is None:
        return None
    started = time.perf_counter()
    try:
        raw = await client.get(key)
        duration_ms = (time.perf_counter() - started) * 1000.0
        if raw is None:
            record_external_call_metric(
                service="upstash_redis",
                operation="get",
                status="miss",
                duration_ms=duration_ms,
            )
            return None
        record_external_call_metric(
            service="upstash_redis",
            operation="get",
            status="hit",
            duration_ms=duration_ms,
        )
        if isinstance(raw, (dict, list)):
            return raw
        return json.loads(raw)
    except Exception:
        record_external_call_metric(
            service="upstash_redis",
            operation="get",
            status="error",
            duration_ms=(time.perf_counter() - started) * 1000.0,
        )
        logger.debug("Redis GET failed for key=%s; falling back to Postgres.", key)
        return None


async def cache_set_json(
    key: str,
    value: Any,
    ttl_seconds: int | None = None,
) -> bool:
    """Encode and write a JSON value to Upstash Redis with TTL; never raises."""
    client = get_redis_client()
    if client is None:
        return False
    ttl = settings.redis_cache_ttl_seconds if ttl_seconds is None else ttl_seconds
    try:
        payload = json.dumps(value, default=str)
        await client.set(key, payload, ex=max(1, int(ttl)))
        return True
    except Exception:
        logger.debug("Redis SET failed for key=%s; continuing without cache write.", key)
        return False


async def cache_delete(key: str) -> bool:
    """Delete a key from Upstash Redis; never raises."""
    client = get_redis_client()
    if client is None:
        return False
    try:
        await client.delete(key)
        return True
    except Exception:
        logger.debug("Redis DELETE failed for key=%s.", key)
        return False


async def check_rate_limit(
    key: str,
    max_requests: int,
    window_seconds: int,
) -> bool | None:
    """Fixed-window distributed rate limit check via Redis INCR+EXPIRE.

    Returns True if allowed, False if limited, or None if Redis is unavailable
    so callers can fall back cleanly to an in-memory limiter.
    """
    client = get_redis_client()
    if client is None:
        return None
    try:
        count = int(await client.incr(key))
        if count == 1:
            await client.expire(key, max(1, int(window_seconds)))
        return count <= max_requests
    except Exception:
        logger.debug("Redis rate limit check failed for key=%s; falling back.", key)
        return None
