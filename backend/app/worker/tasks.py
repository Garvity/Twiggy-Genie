"""Celery tasks for proactive order-status tracking.

Design notes
------------
* The transition rule itself is unchanged — these tasks call the same idempotent
  ``advance_orders_batch`` used by the read-time lazy simulation, so SSE, REST and the
  worker can never disagree or move an order backwards.
* Tasks are **idempotent**: duplicate deliveries, retries or a restarted worker simply
  re-evaluate ``reached_transitions`` and write nothing new.
* Terminal orders (``DELIVERED`` / ``CANCELLED``) are never touched again, so a tracking
  task can never revive a cancelled order.
* A broker outage is survivable: enqueueing is best-effort (see
  ``app.services.order_tracking.schedule_order_tracking``) and the existing lazy
  simulation on read keeps status correct.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from celery.utils.log import get_task_logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.db import _normalize_async_url
from app.models import Order
from app.services.order_tracking import (
    advance_active_orders,
    schedule_order_tracking,
)
from app.services.simulator import TERMINAL_STATUSES, advance_orders_batch
from app.worker.celery_app import celery_app

logger = get_task_logger(__name__)


def _new_engine() -> Any:
    """Fresh engine per task: Celery runs tasks sync and each task uses its own event loop."""
    return create_async_engine(
        _normalize_async_url(settings.database_url),
        pool_pre_ping=False,
        connect_args={"statement_cache_size": 0},
    )


def _session_factory(engine: Any) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def _advance_one_async(order_id: uuid.UUID) -> str | None:
    engine = _new_engine()
    try:
        async with _session_factory(engine)() as session:
            order = (await session.scalars(select(Order).where(Order.id == order_id))).first()
            if order is None:
                return None
            await advance_orders_batch(session, [order])
            return order.status
    finally:
        await engine.dispose()


async def _sweep_async() -> int:
    engine = _new_engine()
    try:
        async with _session_factory(engine)() as session:
            return await advance_active_orders(session)
    finally:
        await engine.dispose()


@celery_app.task(
    bind=True,
    name="app.worker.tasks.track_order",
    acks_late=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=120,
    retry_jitter=True,
    max_retries=3,
)
def track_order_task(self: Any, order_id: str) -> dict[str, Any]:
    """Advance one order and schedule the next check until it reaches a terminal state.

    Stops (and stops rescheduling) on DELIVERED / CANCELLED, or if the order is gone.
    """
    try:
        parsed_id = uuid.UUID(str(order_id))
    except (ValueError, AttributeError):
        logger.warning("track_order received an invalid order_id=%r", order_id)
        return {"order_id": order_id, "status": None, "terminal": True, "invalid": True}

    status = asyncio.run(_advance_one_async(parsed_id))
    if status is None:
        return {"order_id": order_id, "status": None, "terminal": True}

    terminal = status in TERMINAL_STATUSES
    if not terminal:
        # Re-enqueue one follow-up check; idempotent so a duplicate is harmless.
        schedule_order_tracking(order_id)
    return {"order_id": order_id, "status": status, "terminal": terminal}


@celery_app.task(
    name="app.worker.tasks.sweep_active_orders",
    acks_late=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=120,
    retry_jitter=True,
    max_retries=2,
)
def sweep_active_orders() -> dict[str, Any]:
    """Periodic sweep (Celery beat): advance every non-terminal order that is due.

    This is the safety net that recovers tracking after a worker restart or a lost
    per-order chain. It only reads active statuses, so terminal orders are never touched.
    """
    advanced = asyncio.run(_sweep_async())
    return {"advanced": advanced}
