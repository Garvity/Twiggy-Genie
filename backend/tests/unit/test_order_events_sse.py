"""Unit tests for GET /api/orders/{order_id}/events SSE stream."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_session
from app.main import app
from app.models import User
from app.schemas.order import OrderEventOut, OrderOut


def _order_out(order_id: uuid.UUID, status: str) -> OrderOut:
    now = datetime.now(tz=UTC)
    return OrderOut(
        id=order_id,
        restaurant_id="R001",
        restaurant_name="Test Kitchen",
        confirmation_id=uuid.uuid4(),
        status=status,
        subtotal_paise=30_000,
        delivery_fee_paise=0,
        discount_paise=0,
        total_paise=30_000,
        eta_minutes=25,
        address_snapshot={"city": "Bengaluru", "address": "MG Road"},
        placed_at=now,
        items=[],
        events=[OrderEventOut(status=status, at=now)],
    )


def test_order_events_sse_streams_updates_until_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api.routes import orders as orders_route

    oid = uuid.uuid4()
    user = User(id=uuid.uuid4(), name="Garv", city="Bengaluru", address="MG Road", diet="veg")
    sequence = iter(["PLACED", "ACCEPTED", "DELIVERED"])

    async def _fake_get_order(_session: Any, _user: User, got_id: uuid.UUID) -> OrderOut:
        assert got_id == oid
        return _order_out(oid, next(sequence))

    async def _fake_session() -> Any:
        yield None

    monkeypatch.setattr(orders_route, "get_order", _fake_get_order)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_session] = _fake_session
    try:
        client = TestClient(app)
        resp = client.get(f"/api/orders/{oid}/events?poll_seconds=0.2&max_ticks=5")
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")
        statuses: list[str] = []
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                statuses.append(json.loads(line[5:].strip())["status"])
        assert statuses == ["PLACED", "ACCEPTED", "DELIVERED"]
    finally:
        app.dependency_overrides.clear()


def test_order_events_sse_emits_keepalive_on_unchanged_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.routes import orders as orders_route

    oid = uuid.uuid4()
    user = User(id=uuid.uuid4(), name="Garv", city="Bengaluru", address="MG Road", diet="veg")
    sequence = iter(["PLACED", "PLACED", "DELIVERED"])

    async def _fake_get_order(_session: Any, _user: User, got_id: uuid.UUID) -> OrderOut:
        assert got_id == oid
        return _order_out(oid, next(sequence))

    async def _fake_session() -> Any:
        yield None

    monkeypatch.setattr(orders_route, "get_order", _fake_get_order)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_session] = _fake_session
    try:
        client = TestClient(app)
        resp = client.get(f"/api/orders/{oid}/events?poll_seconds=0.2&max_ticks=5")
        assert resp.status_code == 200
        assert ": keepalive" in resp.text
        statuses = [
            json.loads(line[5:].strip())["status"]
            for line in resp.text.splitlines()
            if line.startswith("data:")
        ]
        assert statuses == ["PLACED", "DELIVERED"]
    finally:
        app.dependency_overrides.clear()


def test_order_events_sse_requires_auth() -> None:
    client = TestClient(app)
    resp = client.get(f"/api/orders/{uuid.uuid4()}/events")
    assert resp.status_code == 401
