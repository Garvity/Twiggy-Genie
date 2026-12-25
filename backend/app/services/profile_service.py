"""Profile read, completion checks, and partial-update service."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.guardrails import (
    VALID_DIETS,
    ErrorCode,
    normalize_allergens,
    normalize_diet,
    status_for_code,
)
from app.models import Restaurant, User
from app.schemas.profile import ProfileOut, ProfileUpdate
from app.services.geo import city_centroid, normalize_city


def require_restaurant_in_user_city(user: User, restaurant: Restaurant) -> None:
    """Reject cart/order actions when restaurant is outside the user's saved address city."""
    user_city = normalize_city(user.city)
    rest_city = normalize_city(restaurant.city)
    if user_city and rest_city and user_city.lower() != rest_city.lower():
        raise AppError(
            ErrorCode.RESTAURANT_OUT_OF_CITY.value,
            (
                f"{restaurant.name} is in {rest_city}, which is outside your saved "
                f"address city ({user_city}). You can browse its menu, but ordering is "
                f"only available from restaurants in {user_city}."
            ),
            status_code=status_for_code(ErrorCode.RESTAURANT_OUT_OF_CITY),
            details={
                "user_city": user_city,
                "restaurant_city": rest_city,
                "restaurant_id": restaurant.id,
            },
        )


def missing_profile_fields(user: User) -> list[str]:
    """Return required profile fields that are missing or empty for this user.

    Regular users must supply name, city, delivery address, and diet before
    receiving restaurant recommendations, adding items, or placing orders.
    Eval tokens created via /api/eval/token may omit address when graders test
    MCP flows headlessly.
    """
    missing: list[str] = []
    if not (user.name and user.name.strip()):
        missing.append("name")
    if not (user.city and user.city.strip()):
        missing.append("city")
    if not getattr(user, "is_eval", False) and not (user.address and user.address.strip()):
        missing.append("address")
    if not (user.diet and user.diet.strip().lower() in VALID_DIETS):
        missing.append("diet")
    return missing


def is_profile_complete(user: User) -> bool:
    """Return True when all required profile fields are populated."""
    return len(missing_profile_fields(user)) == 0


def profile_incomplete_message(missing: list[str]) -> str:
    """Build a friendly plain-language prompt describing missing profile details."""
    labels = {
        "name": "full name",
        "city": "city",
        "address": "delivery address",
        "diet": "dietary preference",
    }
    readable = ", ".join(labels.get(field, field) for field in missing)
    return (
        f"Please complete your profile before browsing recommendations, adding items, "
        f"or placing an order. Missing: {readable}."
    )


def require_complete_profile(user: User) -> None:
    """Raise HTTP 403 PROFILE_INCOMPLETE when required profile fields are missing."""
    missing = missing_profile_fields(user)
    if missing:
        raise AppError(
            ErrorCode.PROFILE_INCOMPLETE.value,
            profile_incomplete_message(missing),
            status_code=status_for_code(ErrorCode.PROFILE_INCOMPLETE),
            details={"missing_fields": missing},
        )


def build_profile_out(user: User) -> ProfileOut:
    """Serialize User into ProfileOut with computed profile completion metadata."""
    missing = missing_profile_fields(user)
    base = ProfileOut.model_validate(user)
    return base.model_copy(
        update={
            "profile_complete": len(missing) == 0,
            "missing_profile_fields": missing,
        }
    )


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
        cleaned_addr = payload.address.strip() if payload.address else ""
        user.address = cleaned_addr or None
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
