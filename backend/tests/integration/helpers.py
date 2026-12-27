"""Shared user creation helper for integration tests."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.guardrails import normalize_allergens, normalize_diet
from app.models import User
from app.schemas.common import rupees_to_paise
from app.services.geo import city_centroid, normalize_city


async def create_test_user_and_token(
    session: AsyncSession,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 500,
    address: str = "12th Main, Indiranagar",
    name: str = "Test Diner",
    token_kind: str = "user",
) -> tuple[str, User]:
    """Insert a registered test user with a complete profile and return (jwt, user)."""
    canonical_city = normalize_city(city) or "Bengaluru"
    coords = city_centroid(canonical_city)
    uid = uuid.uuid4()
    user = User(
        id=uid,
        firebase_uid=f"fb-test-{uid.hex[:12]}",
        email=f"test-{uid.hex[:12]}@example.com",
        name=name,
        address=address,
        city=canonical_city,
        lat=coords[0] if coords else None,
        lng=coords[1] if coords else None,
        diet=normalize_diet(diet),
        allergens=list(normalize_allergens(allergens or [])),
        default_budget_paise=rupees_to_paise(budget),
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    from app.core.security import TokenKind

    kind: TokenKind = "mcp" if token_kind == "mcp" else "user"
    return create_access_token(user.id, kind=kind), user
