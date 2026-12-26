"""Lazy deterministic order lifecycle simulator (no background workers required)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from app.core.config import settings
from app.models import ORDER_FLOW, Order, OrderEvent, OrderStatus

# Cumulative seconds after placed_at for each forward stage at SIM_SPEED=1.
STAGE_OFFSETS_SECONDS: tuple[tuple[OrderStatus, float], ...] = (
    (OrderStatus.PLACED, 0.0),
    (OrderStatus.ACCEPTED, 30.0),
    (OrderStatus.PREPARING, 90.0),
    (OrderStatus.OUT_FOR_DELIVERY, 300.0),
    (OrderStatus.DELIVERED, 600.0),
)

CANCELLABLE_STATUSES: frozenset[OrderStatus] = frozenset(
    {OrderStatus.PLACED, OrderStatus.ACCEPTED, OrderStatus.PREPARING}
)

TERMINAL_STATUSES: frozenset[str] = frozenset(
    {OrderStatus.DELIVERED.value, OrderStatus.CANCELLED.value}
)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def reached_transitions(
    placed_at: datetime,
    now: datetime,
    *,
    sim_speed: float = 1.0,
) -> list[tuple[OrderStatus, datetime]]:
    """Return all forward (status, timestamp) transitions reached by `now`."""
    speed = max(sim_speed, 0.01)
    start = _ensure_utc(placed_at)
    current = _ensure_utc(now)
    elapsed = max(0.0, (current - start).total_seconds())

    reached: list[tuple[OrderStatus, datetime]] = []
    for status, base_offset in STAGE_OFFSETS_SECONDS:
        scaled_offset = base_offset / speed
        if elapsed >= scaled_offset:
            reached.append((status, start + timedelta(seconds=scaled_offset)))
    return reached


def expected_status(
    placed_at: datetime,
    now: datetime,
    *,
    sim_speed: float = 1.0,
) -> OrderStatus:
    """Return the simulated OrderStatus at `now` for an order placed at `placed_at`."""
    transitions = reached_transitions(placed_at, now, sim_speed=sim_speed)
    return transitions[-1][0] if transitions else OrderStatus.PLACED


def can_cancel(status: str | OrderStatus) -> bool:
    """Allow cancellation only before OUT_FOR_DELIVERY."""
    try:
        parsed = status if isinstance(status, OrderStatus) else OrderStatus(status)
    except ValueError:
        return False
    return parsed in CANCELLABLE_STATUSES


def status_rank(status: str) -> int:
    try:
        return ORDER_FLOW.index(OrderStatus(status))
    except ValueError:
        return -1


async def advance_orders_batch(
    session: AsyncSession,
    orders: list[Order],
    *,
    now: datetime | None = None,
    sim_speed: float | None = None,
) -> int:
    """Persist reached transitions for multiple orders in one bulk insert and commit."""
    if not orders:
        return 0

    current_time = _ensure_utc(now or datetime.now(tz=UTC))
    speed = settings.sim_speed if sim_speed is None else sim_speed

    event_rows: list[dict[str, object]] = []
    pending_updates: list[tuple[Order, str, list[OrderEvent]]] = []

    for order in orders:
        if order.status in TERMINAL_STATUSES:
            continue
        transitions = reached_transitions(order.placed_at, current_time, sim_speed=speed)
        if not transitions:
            continue
        target_status = transitions[-1][0]
        current_rank = status_rank(order.status)
        if status_rank(target_status.value) <= current_rank:
            continue

        new_events: list[OrderEvent] = []
        for stage, ts in transitions:
            if status_rank(stage.value) > current_rank:
                event_rows.append({"order_id": order.id, "status": stage.value, "at": ts})
                new_events.append(OrderEvent(order_id=order.id, status=stage.value, at=ts))
        pending_updates.append((order, target_status.value, new_events))

    if not pending_updates:
        return 0

    if event_rows:
        stmt = (
            pg_insert(OrderEvent)
            .values(event_rows)
            .on_conflict_do_nothing(constraint="uq_order_events_order_status")
        )
        await session.execute(stmt)

    for order, next_status, new_events in pending_updates:
        order.status = next_status
        existing_events = list(order.events)
        existing_statuses = {ev.status for ev in existing_events}
        for ev in new_events:
            if ev.status not in existing_statuses:
                existing_events.append(ev)
                existing_statuses.add(ev.status)
        existing_events.sort(key=lambda ev: _ensure_utc(ev.at))
        # Update loaded relationship in memory without queueing duplicate INSERTs.
        set_committed_value(order, "events", existing_events)

    await session.commit()
    return len(pending_updates)


async def advance_order_if_needed(
    session: AsyncSession,
    order: Order,
    *,
    now: datetime | None = None,
    sim_speed: float | None = None,
) -> bool:
    """Persist any newly reached lifecycle transitions idempotently. Returns True if updated."""
    updated = await advance_orders_batch(session, [order], now=now, sim_speed=sim_speed)
    return updated > 0
