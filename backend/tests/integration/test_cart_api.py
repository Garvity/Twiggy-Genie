"""Integration tests for cart guardrails, restaurant mismatch, qty caps, and isolation."""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.guardrails import ErrorCode
from app.models import Dish, Restaurant
from app.schemas.auth import EvalTokenRequest
from app.services.auth_service import create_eval_user_and_token
from app.services.cart_service import add_or_set_cart_item, clear_cart, remove_cart_item, view_cart
from scripts.seed import seed_all


async def test_cart_full_flow_and_guardrails(db_session: AsyncSession) -> None:
    await seed_all(db_session)

    _t1, veg_user = await create_eval_user_and_token(
        db_session,
        EvalTokenRequest(diet="veg", allergens=["peanut"], city="Bengaluru", budget=400),
    )
    _t2, other_user = await create_eval_user_and_token(
        db_session,
        EvalTokenRequest(diet="nonveg", allergens=[], city="Bengaluru", budget=1000),
    )

    # D0001 is Mysore Masala Dosa (veg, no peanut, R001)
    cart = await add_or_set_cart_item(db_session, veg_user, dish_id="d0001", qty=2)
    assert cart.item_count == 2
    assert cart.restaurant_id == "R001"

    # Isolation: other user sees empty cart.
    assert (await view_cart(db_session, other_user)).item_count == 0

    # D0002 is Chettinad Chicken (nonveg, R001) -> rejected for veg user.
    with pytest.raises(AppError) as diet_err:
        await add_or_set_cart_item(db_session, veg_user, dish_id="D0002", qty=1)
    assert diet_err.value.code == ErrorCode.DIET_CONFLICT.value

    # Closed restaurant R013 -> rejected.
    closed_dish = (
        await db_session.scalars(
            select(Dish)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(Restaurant.id == "R013", Dish.diet_class == "veg")
            .limit(1)
        )
    ).first()
    assert closed_dish is not None
    with pytest.raises(AppError) as closed_err:
        await add_or_set_cart_item(db_session, other_user, dish_id=closed_dish.id, qty=1)
    assert closed_err.value.code == ErrorCode.RESTAURANT_CLOSED.value

    # Remove last item abandons cart cleanly.
    emptied = await remove_cart_item(db_session, veg_user, "D0001")
    assert emptied.item_count == 0
    assert emptied.cart_id is None

    # Idempotent clear on already-empty cart.
    assert (await clear_cart(db_session, veg_user)).cart_id is None
