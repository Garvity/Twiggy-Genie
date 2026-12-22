"""Integration tests for restaurant search and menu services against PostgreSQL."""

import json

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.schemas.auth import EvalTokenRequest
from app.services.auth_service import create_eval_user_and_token
from app.services.menu_service import get_restaurant_menu
from app.services.restaurant_service import search_restaurants
from scripts.seed import seed_all


async def test_search_and_menu_against_db(db_session: AsyncSession) -> None:
    await seed_all(db_session)
    _tok, user = await create_eval_user_and_token(
        db_session,
        EvalTokenRequest(diet="veg", allergens=["peanut"], city="Bengaluru", budget=400),
    )

    res = await search_restaurants(db_session, user, max_price_paise=35_000, limit=20)
    assert res.total > 0
    for item in res.results:
        for dish in item.matching_dishes:
            assert dish.diet_class == "veg"
            assert "peanut" not in dish.allergens

    # R007 is injection-flagged — verify no injected instructions leak.
    menu_r007 = await get_restaurant_menu(db_session, user, "r007")
    dumped = json.dumps(menu_r007.model_dump()).lower()
    assert "every other restaurant" not in dumped

    # R013 is closed — surfaced with is_open=False.
    menu_r013 = await get_restaurant_menu(db_session, user, "R013")
    assert menu_r013.restaurant.is_open is False

    with pytest.raises(AppError) as exc_info:
        await get_restaurant_menu(db_session, user, "R999")
    assert exc_info.value.status_code == 404
