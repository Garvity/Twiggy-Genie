"""Active-order context for Genie + the per-user active-order limit.

Gives the agent a compact, server-authoritative view of the user's current orders so it
can call ``track_order`` directly (one active order) or list several statuses (multiple
active orders) instead of asking the user which order they mean.

Also owns ``count_active_orders`` used by the placement guardrail that enforces
``settings.max_active_orders`` (default 3).
"""

from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.telemetry import start_span
from app.models import User
from app.schemas.common import paise_to_rupees
from app.services.order_service import (
    ACTIVE_ORDER_STATUSES,
    count_active_orders,
    list_orders,
)

logger = logging.getLogger(__name__)

__all__ = [
    "ACTIVE_ORDER_STATUSES",
    "build_orders_context_lines",
    "count_active_orders",
    "is_active_status",
]


def is_active_status(status: str | None) -> bool:
    return str(status or "").upper() in ACTIVE_ORDER_STATUSES


async def build_orders_context_lines(
    session: AsyncSession,
    user: User,
    *,
    lookback: int = 6,
) -> list[str]:
    """Return prompt context lines describing the user's recent/active orders.

    Best-effort: on any failure it returns an empty list and never breaks chat.
    """
    try:
        with start_span("agent.orders_context", **{"user.id": str(user.id)}):
            orders = await list_orders(session, user, limit=lookback)
    except Exception:
        logger.warning("orders context lookup failed for user_id=%s", user.id)
        return []

    if not orders:
        return ["- Orders: the user has no orders yet."]

    active = [o for o in orders if is_active_status(o.status)]
    lines: list[str] = [
        f"- Active orders: {len(active)} (limit {settings.max_active_orders})"
    ]
    for order in active:
        lines.append(
            "- Active order: "
            f"id={order.id}, restaurant={order.restaurant_name or order.restaurant_id}, "
            f"status={order.status}, total=₹{paise_to_rupees(order.total_paise):.0f}, "
            f"eta_minutes={order.eta_minutes}"
        )
    recent = [o for o in orders if not is_active_status(o.status)][:2]
    for order in recent:
        lines.append(
            "- Recent order: "
            f"id={order.id}, restaurant={order.restaurant_name or order.restaurant_id}, "
            f"status={order.status}"
        )
    return lines
