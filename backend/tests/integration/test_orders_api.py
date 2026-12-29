"""Integration tests for full order flow, lazy simulator progression, and cancellation."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.guardrails import ErrorCode
from app.models import Order, OrderStatus
from app.services.cart_service import add_or_set_cart_item, view_cart
from app.services.confirmation_service import create_order_preview
from app.services.order_service import cancel_order, get_order, place_order
from app.services.simulator import advance_order_if_needed
from scripts.seed import seed_all
from tests.integration.helpers import create_test_user_and_token


async def test_order_lifecycle_and_cancel_rules(db_session: AsyncSession) -> None:
    await seed_all(db_session)
    _tok, user = await create_test_user_and_token(
        db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000
    )

    await add_or_set_cart_item(db_session, user, dish_id="D0001", qty=2)
    t0 = datetime.now(tz=UTC)
    preview = await create_order_preview(db_session, user, now=t0)
    order = await place_order(db_session, user, confirmation_id=preview.confirmation_id, now=t0)
    assert order.status == "PLACED"
    assert (await view_cart(db_session, user)).item_count == 0

    # Simulator advances to OUT_FOR_DELIVERY at 50% of order.eta_minutes -> cancel must fail
    half_eta_sec = order.eta_minutes * 30
    before_half = await get_order(
        db_session, user, order.id, now=t0 + timedelta(seconds=half_eta_sec - 5)
    )
    assert before_half.status == "PREPARING"

    tracked = await get_order(
        db_session, user, order.id, now=t0 + timedelta(seconds=half_eta_sec + 5)
    )
    assert tracked.status == "OUT_FOR_DELIVERY"
    assert len(tracked.events) >= 4

    with pytest.raises(AppError) as cancel_err:
        await cancel_order(
            db_session, user, order.id, now=t0 + timedelta(seconds=half_eta_sec + 5)
        )
    assert cancel_err.value.code == ErrorCode.ORDER_NOT_CANCELLABLE.value

    # DELIVERED is reached exactly at order.eta_minutes (not before)
    almost_done = await get_order(
        db_session, user, order.id, now=t0 + timedelta(minutes=order.eta_minutes, seconds=-1)
    )
    assert almost_done.status == "OUT_FOR_DELIVERY"
    delivered = await get_order(
        db_session, user, order.id, now=t0 + timedelta(minutes=order.eta_minutes)
    )
    assert delivered.status == "DELIVERED"
    assert delivered.eta_minutes == order.eta_minutes

    # Fresh order cancelled while PLACED succeeds
    await add_or_set_cart_item(db_session, user, dish_id="D0001", qty=1)
    p2 = await create_order_preview(db_session, user, now=t0)
    o2 = await place_order(db_session, user, confirmation_id=p2.confirmation_id, now=t0)
    cancelled = await cancel_order(db_session, user, o2.id, now=t0 + timedelta(seconds=10))
    assert cancelled.status == "CANCELLED"


@pytest.mark.parametrize(
    ("eta_minutes", "sim_speed", "expected_real_minutes"),
    [
        (20, 1.0, 20.0),
        (30, 1.0, 30.0),
        (45, 1.0, 45.0),
        (30, 2.0, 15.0),
        (30, 3.0, 10.0),
    ],
)
async def test_eta_simulation_boundaries_and_idempotency_in_db(
    db_session: AsyncSession,
    eta_minutes: int,
    sim_speed: float,
    expected_real_minutes: float,
) -> None:
    """Verify ETA-synced transitions, SIM_SPEED scaling, immutability, and idempotency in PG."""
    await seed_all(db_session)
    _tok, user = await create_test_user_and_token(
        db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000
    )
    await add_or_set_cart_item(db_session, user, dish_id="D0001", qty=1)
    t0 = datetime(2026, 12, 27, 12, 0, 0, tzinfo=UTC)
    preview = await create_order_preview(db_session, user, now=t0)
    created = await place_order(db_session, user, confirmation_id=preview.confirmation_id, now=t0)

    # Set the stored eta_minutes explicitly so each scenario (20/30/45) runs without waiting.
    order = await db_session.get(Order, created.id)
    assert order is not None
    order.eta_minutes = eta_minutes
    await db_session.commit()
    await db_session.refresh(order, attribute_names=["events"])

    real_total_sec = expected_real_minutes * 60.0
    checks = [
        (real_total_sec * 0.05 - 1, OrderStatus.PLACED.value),
        (real_total_sec * 0.05, OrderStatus.ACCEPTED.value),
        (real_total_sec * 0.15, OrderStatus.PREPARING.value),
        (real_total_sec * 0.50 - 1, OrderStatus.PREPARING.value),
        (real_total_sec * 0.50, OrderStatus.OUT_FOR_DELIVERY.value),
        (real_total_sec - 1, OrderStatus.OUT_FOR_DELIVERY.value),
        (real_total_sec, OrderStatus.DELIVERED.value),
        (real_total_sec + 60, OrderStatus.DELIVERED.value),
    ]
    for offset_sec, expected in checks:
        now = t0 + timedelta(seconds=offset_sec)
        await advance_order_if_needed(db_session, order, now=now, sim_speed=sim_speed)
        assert order.status == expected
        assert order.eta_minutes == eta_minutes

    # Repeated read after DELIVERED is a no-op with exactly 5 unique events in order.
    updated_again = await advance_order_if_needed(
        db_session, order, now=t0 + timedelta(seconds=real_total_sec + 120), sim_speed=sim_speed
    )
    assert updated_again is False
    assert [ev.status for ev in order.events] == [
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    ]
    assert order.eta_minutes == eta_minutes


async def test_lazy_catchup_and_independent_etas_in_db(db_session: AsyncSession) -> None:
    """Verify two orders with different ETAs advance independently on lazy catch-up."""
    await seed_all(db_session)
    _tok, user = await create_test_user_and_token(
        db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000
    )
    t0 = datetime(2026, 12, 27, 12, 0, 0, tzinfo=UTC)

    await add_or_set_cart_item(db_session, user, dish_id="D0001", qty=1)
    p1 = await create_order_preview(db_session, user, now=t0)
    c1 = await place_order(db_session, user, confirmation_id=p1.confirmation_id, now=t0)

    await add_or_set_cart_item(db_session, user, dish_id="D0001", qty=1)
    p2 = await create_order_preview(db_session, user, now=t0)
    c2 = await place_order(db_session, user, confirmation_id=p2.confirmation_id, now=t0)

    o1 = await db_session.get(Order, c1.id)
    o2 = await db_session.get(Order, c2.id)
    assert o1 is not None and o2 is not None
    o1.eta_minutes = 20
    o2.eta_minutes = 45
    await db_session.commit()

    check_at = t0 + timedelta(minutes=25)
    fetched1 = await get_order(db_session, user, o1.id, now=check_at)
    fetched2 = await get_order(db_session, user, o2.id, now=check_at)

    assert fetched1.status == "DELIVERED"
    assert fetched1.eta_minutes == 20
    assert len(fetched1.events) == 5

    assert fetched2.status == "OUT_FOR_DELIVERY"
    assert fetched2.eta_minutes == 45
    assert len(fetched2.events) == 4


async def test_cancel_rejected_once_preparing_started(db_session: AsyncSession) -> None:
    """Cancellation closes the moment PREPARING begins (before OUT_FOR_DELIVERY)."""
    await seed_all(db_session)
    _tok, user = await create_test_user_and_token(
        db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000
    )

    await add_or_set_cart_item(db_session, user, dish_id="D0001", qty=1)
    t0 = datetime.now(tz=UTC)
    preview = await create_order_preview(db_session, user, now=t0)
    order = await place_order(db_session, user, confirmation_id=preview.confirmation_id, now=t0)

    # PREPARING starts at 15% of the order ETA.
    preparing_sec = order.eta_minutes * 60 * 0.15 + 5
    with pytest.raises(AppError) as err:
        await cancel_order(db_session, user, order.id, now=t0 + timedelta(seconds=preparing_sec))
    assert err.value.code == ErrorCode.ORDER_NOT_CANCELLABLE.value

    # Order remains in PREPARING (cancellation did not mutate it).
    fresh = await get_order(db_session, user, order.id, now=t0 + timedelta(seconds=preparing_sec))
    assert fresh.status == "PREPARING"


async def test_repeat_cancel_is_rejected_and_cancelled_order_is_sticky(
    db_session: AsyncSession,
) -> None:
    await seed_all(db_session)
    _tok, user = await create_test_user_and_token(
        db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000
    )

    await add_or_set_cart_item(db_session, user, dish_id="D0001", qty=1)
    t0 = datetime.now(tz=UTC)
    preview = await create_order_preview(db_session, user, now=t0)
    order = await place_order(db_session, user, confirmation_id=preview.confirmation_id, now=t0)

    first = await cancel_order(db_session, user, order.id, now=t0 + timedelta(seconds=5))
    assert first.status == "CANCELLED"

    with pytest.raises(AppError) as err:
        await cancel_order(db_session, user, order.id, now=t0 + timedelta(seconds=10))
    assert err.value.code == ErrorCode.ORDER_NOT_CANCELLABLE.value

    # Lazy simulator must never revive a cancelled order as time passes.
    later = await get_order(db_session, user, order.id, now=t0 + timedelta(minutes=30))
    assert later.status == "CANCELLED"


async def test_cancel_other_users_order_is_not_found(db_session: AsyncSession) -> None:
    await seed_all(db_session)
    _tok, owner = await create_test_user_and_token(
        db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000
    )
    _tok2, other = await create_test_user_and_token(
        db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000
    )

    await add_or_set_cart_item(db_session, owner, dish_id="D0001", qty=1)
    t0 = datetime.now(tz=UTC)
    preview = await create_order_preview(db_session, owner, now=t0)
    order = await place_order(db_session, owner, confirmation_id=preview.confirmation_id, now=t0)

    with pytest.raises(AppError) as err:
        await cancel_order(db_session, other, order.id, now=t0 + timedelta(seconds=5))
    assert err.value.code == ErrorCode.NOT_FOUND.value
