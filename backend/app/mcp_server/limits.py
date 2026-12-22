"""Lightweight in-memory per-user sliding-window rate limiter for MCP tool calls."""

from __future__ import annotations

import time
from collections import defaultdict, deque


def parse_rate_limit(spec: str) -> tuple[int, float]:
    """Parse '<count>/<unit>' (e.g. '120/minute') into (max_requests, window_seconds)."""
    raw = (spec or "120/minute").strip().lower()
    count_str, _, unit = raw.partition("/")
    max_requests = max(1, int(count_str))
    units = {
        "second": 1.0,
        "sec": 1.0,
        "minute": 60.0,
        "min": 60.0,
        "hour": 3600.0,
        "hr": 3600.0,
    }
    return max_requests, units.get(unit.rstrip("s"), 60.0)


class PerUserRateLimiter:
    """Thread-safe-enough single-process sliding window limiter keyed by user id."""

    def __init__(self, max_requests: int = 120, window_seconds: float = 60.0) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, *, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(current)
        return True
