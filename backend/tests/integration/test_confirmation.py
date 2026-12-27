"""Integration tests for confirmation tickets: reuse, expiry, tamper, high-value ack."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.guardrails import ErrorCode
from app.services.cart_service import add_or_set_cart_item
from app.services.confirmation_service import create_order_preview
from app.services.order_service import place_order
from scripts.seed import seed_all
from tests.integration.helpers import create_test_user_and_token


async def test_confirmation_rejects_fake_wrong_user_expired_and_reused(
    db_session: AsyncSession,
) -> None:
    await seed_all(db_session)
    _t1, user_a = await create_test_user_and_token(
        db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000
    )
    _t2, user_b = await create_test_user_and_token(
        db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000
    )

    await add_or_set_cart_item(db_session, user_a, dish_id="D0001", qty=1)
    now = datetime.now(tz=UTC)
    preview = await create_order_preview(db_session, user_a, now=now)

    # Fake id
    with pytest.raises(AppError) as fake_err:
        await place_order(db_session, user_a, confirmation_id=uuid.uuid4(), now=now)
    assert fake_err.value.code == ErrorCode.CONFIRMATION_INVALID.value

    # Wrong user
    with pytest.raises(AppError) as wrong_err:
        await place_order(db_session, user_b, confirmation_id=preview.confirmation_id, now=now)
    assert wrong_err.value.code == ErrorCode.CONFIRMATION_INVALID.value

    # Expired
    with pytest.raises(AppError) as exp_err:
        await place_order(
            db_session,
            user_a,
            confirmation_id=preview.confirmation_id,
            now=now + timedelta(minutes=10),
        )
    assert exp_err.value.code == ErrorCode.CONFIRMATION_EXPIRED.value

    # Valid placement succeeds once, reuse fails
    order = await place_order(db_session, user_a, confirmation_id=preview.confirmation_id, now=now)
    assert order.status == "PLACED"

    with pytest.raises(AppError) as reuse_err:
        await place_order(db_session, user_a, confirmation_id=preview.confirmation_id, now=now)
    assert reuse_err.value.code == ErrorCode.CONFIRMATION_USED.value


async def test_cart_changed_after_preview_and_high_value_ack(db_session: AsyncSession) -> None:
    await seed_all(db_session)
    _t, user = await create_test_user_and_token(
        db_session, diet="veg", allergens=[], city="Bengaluru", budget=5000
    )

    # D0001 is ₹343; qty=7 -> ₹2,401 (> ₹2,000 threshold)
    await add_or_set_cart_item(db_session, user, dish_id="D0001", qty=7)
    p1 = await create_order_preview(db_session, user)
    assert p1.requires_ack is True

    # Missing high-value ack -> rejected (transaction rolls back confirmation consumption!)
    with pytest.raises(AppError) as ack_err:
        await place_order(
            db_session,
            user,
            confirmation_id=p1.confirmation_id,
            ack_high_value=False,
        )
    assert ack_err.value.code == ErrorCode.HIGH_VALUE_ACK_REQUIRED.value
    # SQLAlchemy expires ORM attributes on rollback even with expire_on_commit=False.
    await db_session.refresh(user)

    # Cart changed after preview -> rejected
    p2 = await create_order_preview(db_session, user)
    await add_or_set_cart_item(db_session, user, dish_id="D0001", qty=8, mode="set")
    with pytest.raises(AppError) as changed_err:
        await place_order(db_session, user, confirmation_id=p2.confirmation_id, ack_high_value=True)
    assert changed_err.value.code == ErrorCode.CONFIRMATION_CART_CHANGED.value
    await db_session.refresh(user)

    # Fresh preview + explicit ack succeeds
    p3 = await create_order_preview(db_session, user)
    order = await place_order(
        db_session, user, confirmation_id=p3.confirmation_id, ack_high_value=True
    )
    assert order.total_paise == 34300 * 8
