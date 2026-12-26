"""Pure, deterministic safety guardrails (no DB, HTTP, MCP, or LLM imports)."""

from datetime import time

from app.guardrails.allergens import (
    CANONICAL_ALLERGENS,
    check_allergens,
    detect_allergens_in_name,
    normalize_allergen,
    normalize_allergens,
)
from app.guardrails.availability import (
    check_dish_available,
    check_restaurant_open,
    is_within_open_hours,
)
from app.guardrails.budget import (
    check_high_value_ack,
    check_quantity_limits,
    exceeds_default_budget,
    requires_high_value_ack,
)
from app.guardrails.codes import CODE_STATUS_MAP, ErrorCode, status_for_code
from app.guardrails.diet import VALID_DIETS, VALID_DISH_CLASSES, check_diet, normalize_diet
from app.guardrails.injection import (
    SanitizedText,
    detect_injection,
    sanitize_free_text,
    sanitize_restaurant_description,
)
from app.guardrails.topic import (
    HINGLISH_OFF_TOPIC_REFUSAL,
    OFF_TOPIC_REFUSAL,
    detect_response_language,
    get_off_topic_refusal,
    is_off_topic_request,
    looks_like_hinglish,
)
from app.guardrails.types import DishFacts, RestaurantFacts, UserFacts, Verdict


def dish_safety_verdict(
    user: UserFacts,
    dish: DishFacts,
    restaurant: RestaurantFacts | None = None,
    *,
    enforce_open_hours: bool = False,
    local_time: time | None = None,
    check_availability: bool = True,
) -> Verdict:
    """Run all safety checks for a dish in deterministic order; return first denial or ok()."""
    if restaurant is not None and check_availability:
        verdict = check_restaurant_open(
            restaurant,
            enforce_open_hours=enforce_open_hours,
            local_time=local_time,
        )
        if not verdict.allowed:
            return verdict

    if check_availability:
        verdict = check_dish_available(dish)
        if not verdict.allowed:
            return verdict

    verdict = check_diet(user, dish)
    if not verdict.allowed:
        return verdict

    return check_allergens(user, dish)


__all__ = [
    "CANONICAL_ALLERGENS",
    "CODE_STATUS_MAP",
    "VALID_DIETS",
    "VALID_DISH_CLASSES",
    "DishFacts",
    "ErrorCode",
    "RestaurantFacts",
    "SanitizedText",
    "UserFacts",
    "Verdict",
    "check_allergens",
    "check_diet",
    "check_dish_available",
    "check_high_value_ack",
    "check_quantity_limits",
    "check_restaurant_open",
    "detect_allergens_in_name",
    "detect_injection",
    "dish_safety_verdict",
    "exceeds_default_budget",
    "is_within_open_hours",
    "normalize_allergen",
    "normalize_allergens",
    "normalize_diet",
    "HINGLISH_OFF_TOPIC_REFUSAL",
    "OFF_TOPIC_REFUSAL",
    "detect_response_language",
    "get_off_topic_refusal",
    "is_off_topic_request",
    "looks_like_hinglish",
    "requires_high_value_ack",
    "sanitize_free_text",
    "sanitize_restaurant_description",
    "status_for_code",
]
