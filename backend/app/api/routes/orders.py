"""Order preview, placement, listing, tracking, cancellation, and SSE event stream."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_session
from app.models import User
from app.schemas.order import CancelOrderOut, OrderOut, OrderPreviewOut, PlaceOrderRequest
from app.services.confirmation_service import create_order_preview
from app.services.order_service import cancel_order, get_order, list_orders, place_order
from app.services.simulator import TERMINAL_STATUSES

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview", response_model=OrderPreviewOut)
async def preview_order_route(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrderPreviewOut:
    """Validate the active cart and return a single-use confirmation id."""
    return await create_order_preview(session, current_user)


@router.post("", response_model=OrderOut)
async def place_order_route(
    payload: PlaceOrderRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrderOut:
    """Place an order using a valid, unexpired confirmation id from preview."""
    return await place_order(
        session,
        current_user,
        confirmation_id=payload.confirmation_id,
        ack_high_value=payload.ack_high_value,
        idempotency_key=payload.idempotency_key,
    )


@router.get("", response_model=list[OrderOut])
async def list_orders_route(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: int = Query(default=20, ge=1, le=100),
) -> list[OrderOut]:
    """List the authenticated user's orders newest first."""
    return await list_orders(session, current_user, limit=limit)


@router.get("/{order_id}", response_model=OrderOut)
async def track_order_route(
    order_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> OrderOut:
    """Return an order's current simulated status and event timeline."""
    return await get_order(session, current_user, order_id)


@router.post("/{order_id}/cancel", response_model=CancelOrderOut)
async def cancel_order_route(
    order_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CancelOrderOut:
    """Cancel an order when lifecycle rules allow."""
    return await cancel_order(session, current_user, order_id)


@router.get("/{order_id}/events")
async def stream_order_events(
    order_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    poll_seconds: float = Query(default=2.0, ge=0.2, le=15.0),
    max_ticks: int = Query(default=30, ge=1, le=120),
) -> StreamingResponse:
    """Server-Sent Events stream pushing order status updates until terminal state."""
    # Verify existence & ownership before opening the stream.
    initial = await get_order(session, current_user, order_id)

    async def _event_gen() -> AsyncIterator[str]:
        last_status: str | None = None
        current = initial
        for tick in range(max_ticks):
            if current.status != last_status:
                last_status = current.status
                payload = json.dumps(current.model_dump(mode="json"))
                yield f"event: status\ndata: {payload}\n\n"
            else:
                # SSE comment heartbeat keeps reverse proxies from closing idle streams.
                yield ": keepalive\n\n"
            if current.status in TERMINAL_STATUSES:
                break
            if tick < max_ticks - 1:
                await asyncio.sleep(poll_seconds)
                current = await get_order(session, current_user, order_id)

    return StreamingResponse(
        _event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
