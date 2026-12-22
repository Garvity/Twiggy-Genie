"""Profile read and partial-update service."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.guardrails import normalize_allergens, normalize_diet
from app.models import User
from app.schemas.profile import ProfileUpdate
from app.services.geo import city_centroid, normalize_city


async def update_profile(
    session: AsyncSession,
    user: User,
    payload: ProfileUpdate,
) -> User:
    """Apply partial updates to a user's safety profile and delivery location."""
    fields = payload.model_fields_set

    if "name" in fields and payload.name is not None:
        user.name = payload.name.strip()

    if "city" in fields and payload.city is not None:
        canonical = normalize_city(payload.city) or payload.city.strip()
        user.city = canonical
        # Refresh centroid only when caller changed city without sending explicit coords.
        if "lat" not in fields and "lng" not in fields:
            coords = city_centroid(canonical)
            if coords is not None:
                user.lat, user.lng = coords

    if "address" in fields:
        user.address = payload.address
    if "lat" in fields:
        user.lat = payload.lat
    if "lng" in fields:
        user.lng = payload.lng

    if "diet" in fields and payload.diet is not None:
        user.diet = normalize_diet(payload.diet)

    if "allergens" in fields and payload.allergens is not None:
        user.allergens = list(normalize_allergens(payload.allergens))

    if "default_budget_paise" in fields and payload.default_budget_paise is not None:
        user.default_budget_paise = payload.default_budget_paise

    await session.commit()
    await session.refresh(user)
    return user
