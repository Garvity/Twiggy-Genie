"""Unit tests for the Celery-based proactive order tracking layer."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.core.config import settings
from app.models import Order, OrderStatus
from app.services.order_tracking import (
    ACTIVE_TRACKING_STATUSES,
    advance_active_orders,
    next_expected_status,
    schedule_order_tracking,
)
from app.services.simulator import CANCELLABLE_STATUSES


class _FakeScalars:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def all(self) -> list[Any]:
        return self._items


class _FakeSession:
    """Minimal session capturing writes for the tracking service."""

    def __init__(self, orders: list[Order]) -> None:
        self._orders = orders
        self.executed: list[Any] = []
        self.committed = False
        self.rolled_back = False

    async def scalars(self, _stmt: Any) -> _FakeScalars:
        return _FakeScalars(list(self._orders))

    async def execute(self, stmt: Any) -> Any:
        self.executed.append(stmt)
        return None

    async def commit(self) -> None:
        self.committed = True

    async def rollback(self) -> None:
        self.rolled_back = True


def _make_order(
    *,
    status: str = OrderStatus.PLACED.value,
    placed_at: datetime | None = None,
    eta_minutes: int = 10,
) -> Order:
    return Order(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        restaurant_id="R001",
        confirmation_id=uuid.uuid4(),
        status=status,
        subtotal_paise=10_000,
        total_paise=10_000,
        address_snapshot={},
        eta_minutes=eta_minutes,
        placed_at=placed_at or datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
        events=[],
    )


def test_cancellation_window_is_placed_or_accepted_only() -> None:
    values = {status.value for status in CANCELLABLE_STATUSES}
    assert values == {"PLACED", "ACCEPTED"}


def test_active_tracking_statuses_exclude_terminal() -> None:
    assert "DELIVERED" not in ACTIVE_TRACKING_STATUSES
    assert "CANCELLED" not in ACTIVE_TRACKING_STATUSES
    assert set(ACTIVE_TRACKING_STATUSES) == {
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
    }


async def _advance(session: Any, **kwargs: Any) -> int:
    """Typed shim so the fake session can be passed without mypy complaints."""
    return await advance_active_orders(session, **kwargs)


async def test_advance_active_orders_advances_due_orders_only() -> None:
    t0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    placed = _make_order(placed_at=t0)
    delivered = _make_order(status=OrderStatus.DELIVERED.value, placed_at=t0)
    cancelled = _make_order(status=OrderStatus.CANCELLED.value, placed_at=t0)

    session = _FakeSession([placed, delivered, cancelled])
    advanced = await _advance(session, now=t0 + timedelta(seconds=200))

    assert advanced == 1
    assert placed.status == OrderStatus.PREPARING.value
    # Terminal orders are never touched (no revival of cancelled orders).
    assert delivered.status == OrderStatus.DELIVERED.value
    assert cancelled.status == OrderStatus.CANCELLED.value
    assert session.committed is True


async def test_advance_active_orders_is_idempotent() -> None:
    t0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    order = _make_order(placed_at=t0)
    now = t0 + timedelta(seconds=200)

    await _advance(_FakeSession([order]), now=now)
    status_after_first = order.status

    # Running again at the same time must be a no-op (returns 0, status unchanged).
    second = await _advance(_FakeSession([order]), now=now)
    assert second == 0
    assert order.status == status_after_first


async def test_advance_active_orders_never_regresses_status() -> None:
    t0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    order = _make_order(status=OrderStatus.OUT_FOR_DELIVERY.value, placed_at=t0)
    advanced = await _advance(_FakeSession([order]), now=t0)
    assert advanced == 0
    assert order.status == OrderStatus.OUT_FOR_DELIVERY.value


def test_next_expected_status_matches_simulator() -> None:
    t0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    order = _make_order(placed_at=t0)
    assert next_expected_status(order, now=t0) == "PLACED"
    assert next_expected_status(order, now=t0 + timedelta(seconds=35)) == "ACCEPTED"
    assert next_expected_status(order, now=t0 + timedelta(minutes=10)) == "DELIVERED"


def test_schedule_order_tracking_is_a_noop_without_broker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "celery_broker_url", "", raising=False)
    monkeypatch.setattr(settings, "celery_enabled", True, raising=False)
    assert schedule_order_tracking(uuid.uuid4()) is False


def test_schedule_order_tracking_disabled_even_when_broker_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A broker URL alone must not enqueue anything — Celery is opt-in via CELERY_ENABLED."""
    monkeypatch.setattr(settings, "celery_broker_url", "redis://localhost:6379/0", raising=False)
    monkeypatch.setattr(settings, "celery_enabled", False, raising=False)
    assert settings.celery_active is False

    import app.worker.tasks as tasks_module

    called: list[Any] = []

    class _RecordingTask:
        def apply_async(self, *a: Any, **k: Any) -> None:
            called.append((a, k))

    monkeypatch.setattr(tasks_module, "track_order_task", _RecordingTask())
    assert schedule_order_tracking(uuid.uuid4()) is False
    assert called == []


def test_schedule_order_tracking_is_best_effort(monkeypatch: pytest.MonkeyPatch) -> None:
    """When Celery is enabled and the enqueue blows up, we return False (never raise)."""
    monkeypatch.setattr(settings, "celery_broker_url", "redis://localhost:6379/0", raising=False)
    monkeypatch.setattr(settings, "celery_enabled", True, raising=False)
    assert settings.celery_active is True

    import app.worker.tasks as tasks_module

    class _BoomTask:
        def apply_async(self, *a: Any, **k: Any) -> None:
            raise RuntimeError("broker down")

    monkeypatch.setattr(tasks_module, "track_order_task", _BoomTask())
    assert schedule_order_tracking(uuid.uuid4()) is False


def test_celery_enabled_defaults_to_false() -> None:
    from app.core.config import Settings

    assert Settings.model_fields["celery_enabled"].default is False


def test_rediss_broker_urls_get_explicit_ssl_cert_reqs() -> None:
    """Celery refuses `rediss://` URLs without an explicit ssl_cert_reqs parameter."""
    from app.worker.celery_app import _with_ssl_cert_reqs

    assert _with_ssl_cert_reqs("redis://host:6379").endswith(":6379")
    assert _with_ssl_cert_reqs("redis://host:6379") == "redis://host:6379"
    assert "ssl_cert_reqs=CERT_REQUIRED" in _with_ssl_cert_reqs("rediss://host:6379")
    # Existing explicit value is preserved; extra query params are appended with '&'.
    assert "ssl_cert_reqs=CERT_NONE" in _with_ssl_cert_reqs(
        "rediss://host:6379?ssl_cert_reqs=CERT_NONE"
    )
    assert _with_ssl_cert_reqs("rediss://host:6379?foo=1").endswith(
        "?foo=1&ssl_cert_reqs=CERT_REQUIRED"
    )
