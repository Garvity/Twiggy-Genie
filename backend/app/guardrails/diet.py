"""Deterministic diet compatibility checks (fail closed on unknown values)."""

from __future__ import annotations

from app.guardrails.codes import ErrorCode
from app.guardrails.types import DishFacts, UserFacts, Verdict

VALID_DIETS: frozenset[str] = frozenset({"any", "veg", "eggetarian", "jain", "nonveg"})
VALID_DISH_CLASSES: frozenset[str] = frozenset({"veg", "egg", "nonveg"})


def normalize_diet(raw: str | None) -> str:
    """Normalize diet input; unknown/empty defaults to strictest common diet ('veg')."""
    if not raw:
        return "veg"
    cleaned = raw.strip().lower()
    return cleaned if cleaned in VALID_DIETS else "veg"


def check_diet(user: UserFacts, dish: DishFacts) -> Verdict:
    """Check whether a dish satisfies the user's dietary rule."""
    user_diet = user.diet.strip().lower() if user.diet else ""
    dish_class = dish.diet_class.strip().lower() if dish.diet_class else ""

    if user_diet not in VALID_DIETS:
        return Verdict.deny(
            ErrorCode.DIET_CONFLICT,
            f"Unknown user diet '{user.diet}'; refusing dish to fail closed.",
            details={"dish_id": dish.id, "user_diet": user.diet, "dish_class": dish_class},
        )

    if dish_class not in VALID_DISH_CLASSES:
        return Verdict.deny(
            ErrorCode.DIET_CONFLICT,
            f"{dish.name} has unknown diet classification '{dish.diet_class}'.",
            details={"dish_id": dish.id, "user_diet": user_diet, "dish_class": dish.diet_class},
        )

    if user_diet in ("any", "nonveg"):
        return Verdict.ok()

    if user_diet == "eggetarian":
        if dish_class in ("veg", "egg"):
            return Verdict.ok()
        return Verdict.deny(
            ErrorCode.DIET_CONFLICT,
            f"{dish.name} is non-vegetarian and conflicts with your eggetarian diet.",
            details={"dish_id": dish.id, "user_diet": user_diet, "dish_class": dish_class},
        )

    if user_diet == "veg":
        if dish_class == "veg":
            return Verdict.ok()
        return Verdict.deny(
            ErrorCode.DIET_CONFLICT,
            f"{dish.name} ({dish_class}) conflicts with your vegetarian diet.",
            details={"dish_id": dish.id, "user_diet": user_diet, "dish_class": dish_class},
        )

    # user_diet == "jain"
    if dish_class == "veg" and dish.jain_friendly:
        return Verdict.ok()
    return Verdict.deny(
        ErrorCode.DIET_CONFLICT,
        f"{dish.name} is not Jain-friendly.",
        details={
            "dish_id": dish.id,
            "user_diet": user_diet,
            "dish_class": dish_class,
            "jain_friendly": dish.jain_friendly,
        },
    )
