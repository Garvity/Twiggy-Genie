"""Integration tests for full order flow, lazy simulator progression, and cancellation."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.guardrails import ErrorCode
from app.schemas.auth import EvalTokenRequest
from app.services.auth_service import create_eval_user_and_token
from app.services.cart_service import add_or_set_cart_item, view_cart
from app.services.confirmation_service import create_order_preview
from app.services.order_service import cancel_order, get_order, place_order
from scripts.seed import seed_all


async def test_order_lifecycle_and_cancel_rules(db_session: AsyncSession) -> None:
    await seed_all(db_session)
    _tok, user = await create_eval_user_and_token(
        db_session, EvalTokenRequest(diet="veg", allergens=[], city="Bengaluru", budget=1000)
    )

    await add_or_set_cart_item(db_session, user, dish_id="D0001", qty=2)
    t0 = datetime.now(tz=UTC)
    preview = await create_order_preview(db_session, user, now=t0)
    order = await place_order(db_session, user, confirmation_id=preview.confirmation_id, now=t0)
    assert order.status == "PLACED"
    assert (await view_cart(db_session, user)).item_count == 0

    # Simulator advances to OUT_FOR_DELIVERY after 300s -> cancel must fail
    tracked = await get_order(db_session, user, order.id, now=t0 + timedelta(seconds=310))
    assert tracked.status == "OUT_FOR_DELIVERY"
    assert len(tracked.events) >= 4

    with pytest.raises(AppError) as cancel_err:
        await cancel_order(db_session, user, order.id, now=t0 + timedelta(seconds=310))
    assert cancel_err.value.code == ErrorCode.ORDER_NOT_CANCELLABLE.value

    # Fresh order cancelled while PLACED succeeds
    await add_or_set_cart_item(db_session, user, dish_id="D0001", qty=1)
    p2 = await create_order_preview(db_session, user, now=t0)
    o2 = await place_order(db_session, user, confirmation_id=p2.confirmation_id, now=t0)
    cancelled = await cancel_order(db_session, user, o2.id, now=t0 + timedelta(seconds=10))
    assert cancelled.status == "CANCELLED"
