"""Unified application rate limiting (Redis fixed window + in-memory fallback).

Shared by the MCP runtime and the REST chat endpoints so every caller uses the same
window parsing, Redis keys, and restart-info calculation.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass

from app.core.redis import check_rate_limit_detail


def parse_rate_limit(spec: str) -> tuple[int, float]:
    """Parse '<count>/<unit>' (e.g. '120/minute') into (max_requests, window_seconds)."""
    raw = (spec or "120/minute").strip().lower()
    count_str, _, unit = raw.partition("/")
    try:
        max_requests = max(1, int(count_str))
    except ValueError:
        max_requests = 120
    units = {
        "second": 1.0,
        "sec": 1.0,
        "minute": 60.0,
        "min": 60.0,
        "hour": 3600.0,
        "hr": 3600.0,
    }
    return max_requests, units.get(unit.rstrip("s"), 60.0)


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """Outcome of one rate-limit check, safe to expose in headers and error details."""

    allowed: bool
    limit: int
    window_seconds: float
    remaining: int
    retry_after_seconds: float | None
    backend: str

    def headers(self) -> dict[str, str]:
        """Standard X-RateLimit-* headers; Retry-After is added only when limited."""
        out = {
            "X-RateLimit-Limit": str(self.limit),
            "X-RateLimit-Remaining": str(max(0, self.remaining)),
            "X-RateLimit-Window": str(int(self.window_seconds)),
        }
        if not self.allowed and self.retry_after_seconds is not None:
            out["Retry-After"] = str(max(1, int(round(self.retry_after_seconds))))
        return out


class PerUserRateLimiter:
    """Thread-safe-enough single-process sliding window limiter keyed by user id."""

    def __init__(self, max_requests: int = 120, window_seconds: float = 60.0) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, bucket: deque[float], cutoff: float) -> None:
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def allow(self, key: str, *, now: float | None = None) -> bool:
        allowed, _retry_after = self.check(key, now=now)
        return allowed

    def check(self, key: str, *, now: float | None = None) -> tuple[bool, float | None]:
        """Return (allowed, retry_after_seconds). Retry is None while still allowed."""
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds
        bucket = self._hits[key]
        self._prune(bucket, cutoff)
        if len(bucket) >= self.max_requests:
            oldest = bucket[0]
            retry_after = max(0.0, (oldest + self.window_seconds) - current)
            return False, retry_after
        bucket.append(current)
        return True, None

    def remaining(self, key: str, *, now: float | None = None) -> int:
        current = time.monotonic() if now is None else now
        bucket = self._hits[key]
        self._prune(bucket, current - self.window_seconds)
        return max(0, self.max_requests - len(bucket))


_memory_limiters: dict[tuple[int, float], PerUserRateLimiter] = {}


def _memory_limiter(max_requests: int, window_seconds: float) -> PerUserRateLimiter:
    key = (max_requests, float(window_seconds))
    limiter = _memory_limiters.get(key)
    if limiter is None:
        limiter = PerUserRateLimiter(
            max_requests=max_requests,
            window_seconds=float(window_seconds),
        )
        _memory_limiters[key] = limiter
    return limiter


def reset_memory_limiters() -> None:
    """Drop cached in-memory limiters (used by unit tests)."""
    _memory_limiters.clear()


async def enforce_rate_limit(
    key: str,
    *,
    spec: str | tuple[int, float],
) -> RateLimitDecision:
    """Check and consume one unit of budget for `key`, preferring Redis when configured."""
    if isinstance(spec, str):
        max_requests, window_seconds = parse_rate_limit(spec)
    else:
        max_requests, window_seconds = int(spec[0]), float(spec[1])
    max_requests = max(1, max_requests)
    window_int = max(1, int(window_seconds))

    detail = await check_rate_limit_detail(
        key,
        max_requests=max_requests,
        window_seconds=window_int,
    )
    if detail is not None:
        return RateLimitDecision(
            allowed=detail.allowed,
            limit=max_requests,
            window_seconds=float(window_int),
            remaining=max(0, max_requests - detail.count),
            retry_after_seconds=None if detail.allowed else detail.retry_after_seconds,
            backend="redis",
        )

    limiter = _memory_limiter(max_requests, window_seconds)
    allowed, retry_after = limiter.check(key)
    return RateLimitDecision(
        allowed=allowed,
        limit=max_requests,
        window_seconds=float(window_seconds),
        remaining=limiter.remaining(key),
        retry_after_seconds=retry_after,
        backend="memory",
    )
