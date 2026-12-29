"""Background order-tracking helpers shared by the API and the Celery worker.

The authoritative transition logic lives in ``app.services.simulator`` (lazy, ETA-synced,
idempotent). This module only adds *proactive* advancement: a worker can move active
orders forward without waiting for a client to read them, and the read-time lazy
simulation stays as a fallback so tracking works even when the broker is down.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.telemetry import start_span
from app.models import Order, OrderStatus
from app.services.simulator import (
    advance_orders_batch,
    expected_status,
)

logger = logging.getLogger(__name__)

# Orders that are still being tracked (not delivered, not cancelled).
ACTIVE_TRACKING_STATUSES: tuple[str, ...] = (
    OrderStatus.PLACED.value,
    OrderStatus.ACCEPTED.value,
    OrderStatus.PREPARING.value,
    OrderStatus.OUT_FOR_DELIVERY.value,
)


def next_expected_status(order: Order, *, now: datetime | None = None) -> str:
    """Return the simulated status the order should be in at ``now``."""
    return expected_status(
        order.placed_at,
        now or datetime.now(tz=order.placed_at.tzinfo),
        eta_minutes=order.eta_minutes,
    ).value


async def advance_active_orders(
    session: AsyncSession,
    *,
    now: datetime | None = None,
    limit: int = 200,
) -> int:
    """Advance every non-terminal order one step if its ETA says so.

    Idempotent: ``advance_orders_batch`` skips terminal orders and never moves a status
    backwards, so running this repeatedly (beat, retry, restarted worker) is safe.
    """
    orders = list(
        (
            await session.scalars(
                select(Order).where(Order.status.in_(ACTIVE_TRACKING_STATUSES)).limit(limit)
            )
        ).all()
    )
    if not orders:
        return 0
    return await advance_orders_batch(session, orders, now=now)


async def advance_tracked_order(
    session: AsyncSession,
    order_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> str | None:
    """Advance one order and return its (possibly updated) status, or None if unknown."""
    order = (await session.scalars(select(Order).where(Order.id == order_id))).first()
    if order is None:
        return None
    await advance_orders_batch(session, [order], now=now)
    return order.status


def schedule_order_tracking(order_id: uuid.UUID | str, *, countdown: int | None = None) -> bool:
    """Best-effort enqueue of the first tracking task for a newly placed order.

    Never raises: a broker outage must not fail an order placement. The read-time lazy
    simulation keeps order status correct in the meantime.
    """
    if not settings.celery_active:
        return False
    try:
        from app.worker.tasks import track_order_task

        with start_span("order_tracking.enqueue", order_id=str(order_id)):
            track_order_task.apply_async(
                args=[str(order_id)],
                countdown=(
                    settings.order_tracking_interval_seconds
                    if countdown is None
                    else max(0, countdown)
                ),
            )
        return True
    except Exception:
        logger.warning(
            "could not enqueue order tracking for order_id=%s; lazy simulation remains active",
            order_id,
            exc_info=True,
        )
        return False
