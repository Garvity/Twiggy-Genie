"""Unit tests for the Upstash Redis async client wrapper and graceful degradation."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.core import redis as redis_mod
from app.core.config import settings


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}
        self.fail = False

    async def ping(self) -> str:
        if self.fail:
            raise RuntimeError("boom")
        return "PONG"

    async def get(self, key: str) -> Any:
        if self.fail:
            raise RuntimeError("boom")
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        if self.fail:
            raise RuntimeError("boom")
        self.store[key] = value
        if ex is not None:
            self.ttls[key] = ex
        return True

    async def delete(self, key: str) -> int:
        if self.fail:
            raise RuntimeError("boom")
        return 1 if self.store.pop(key, None) is not None else 0

    async def incr(self, key: str) -> int:
        if self.fail:
            raise RuntimeError("boom")
        val = int(self.store.get(key, 0)) + 1
        self.store[key] = val
        return val

    async def expire(self, key: str, seconds: int) -> bool:
        if self.fail:
            raise RuntimeError("boom")
        self.ttls[key] = seconds
        return True


def setup_function() -> None:
    redis_mod.reset_redis_client()


async def test_unconfigured_redis_degrades_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "upstash_redis_rest_url", "")
    monkeypatch.setattr(settings, "upstash_redis_rest_token", "")

    assert redis_mod.is_redis_configured() is False
    assert redis_mod.get_redis_client() is None
    assert await redis_mod.check_redis_connection() is None
    assert await redis_mod.cache_get_json("k") is None
    assert await redis_mod.cache_set_json("k", {"a": 1}) is False
    assert await redis_mod.cache_delete("k") is False
    assert await redis_mod.check_rate_limit("rl:u1", 5, 60) is None


async def test_cache_and_rate_limit_round_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRedis()
    monkeypatch.setattr(settings, "upstash_redis_rest_url", "https://example.upstash.io")
    monkeypatch.setattr(settings, "upstash_redis_rest_token", "tok")
    monkeypatch.setattr(redis_mod, "get_redis_client", lambda: fake)

    assert await redis_mod.check_redis_connection() is True
    assert await redis_mod.cache_set_json("twiggy:test", {"ok": True}, ttl_seconds=90) is True
    assert fake.ttls["twiggy:test"] == 90
    assert json.loads(fake.store["twiggy:test"]) == {"ok": True}
    assert await redis_mod.cache_get_json("twiggy:test") == {"ok": True}
    assert await redis_mod.cache_delete("twiggy:test") is True
    assert await redis_mod.cache_get_json("twiggy:test") is None

    assert await redis_mod.check_rate_limit("rl:u1", 2, 60) is True
    assert await redis_mod.check_rate_limit("rl:u1", 2, 60) is True
    assert await redis_mod.check_rate_limit("rl:u1", 2, 60) is False
    assert fake.ttls["rl:u1"] == 60


async def test_redis_errors_fall_back_without_raising(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRedis()
    fake.fail = True
    monkeypatch.setattr(settings, "upstash_redis_rest_url", "https://example.upstash.io")
    monkeypatch.setattr(settings, "upstash_redis_rest_token", "tok")
    monkeypatch.setattr(redis_mod, "get_redis_client", lambda: fake)

    assert await redis_mod.check_redis_connection() is False
    assert await redis_mod.cache_get_json("x") is None
    assert await redis_mod.cache_set_json("x", {"a": 1}) is False
    assert await redis_mod.cache_delete("x") is False
    assert await redis_mod.check_rate_limit("rl:x", 10, 60) is None
