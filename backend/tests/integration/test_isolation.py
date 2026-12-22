"""Integration tests proving User A can never access or mutate User B's resources."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.guardrails import ErrorCode
from app.schemas.auth import EvalTokenRequest
from app.services.auth_service import create_eval_user_and_token
from app.services.cart_service import add_or_set_cart_item, remove_cart_item, view_cart
from app.services.confirmation_service import create_order_preview
from app.services.order_service import cancel_order, get_order, list_orders, place_order
from scripts.seed import seed_all


async def test_strict_per_user_isolation(db_session: AsyncSession) -> None:
    await seed_all(db_session)
    _ta, user_a = await create_eval_user_and_token(
        db_session, EvalTokenRequest(diet="veg", allergens=[], city="Bengaluru", budget=1000)
    )
    _tb, user_b = await create_eval_user_and_token(
        db_session, EvalTokenRequest(diet="veg", allergens=[], city="Bengaluru", budget=1000)
    )

    await add_or_set_cart_item(db_session, user_a, dish_id="D0001", qty=1)
    assert (await view_cart(db_session, user_b)).item_count == 0

    with pytest.raises(AppError) as rm_err:
        await remove_cart_item(db_session, user_b, "D0001")
    assert rm_err.value.code == ErrorCode.NOT_FOUND.value

    preview_a = await create_order_preview(db_session, user_a)
    with pytest.raises(AppError) as conf_err:
        await place_order(db_session, user_b, confirmation_id=preview_a.confirmation_id)
    assert conf_err.value.code == ErrorCode.CONFIRMATION_INVALID.value

    order_a = await place_order(db_session, user_a, confirmation_id=preview_a.confirmation_id)
    assert await list_orders(db_session, user_b) == []

    with pytest.raises(AppError) as read_err:
        await get_order(db_session, user_b, order_a.id)
    assert read_err.value.code == ErrorCode.NOT_FOUND.value

    with pytest.raises(AppError) as cancel_err:
        await cancel_order(db_session, user_b, order_a.id)
    assert cancel_err.value.code == ErrorCode.NOT_FOUND.value
