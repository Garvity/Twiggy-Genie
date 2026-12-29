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
from app.guardrails.codes import (
    CODE_SEVERITY,
    CODE_STATUS_MAP,
    GUARDRAIL_ERROR_CODES,
    ErrorCode,
    Severity,
    is_guardrail_code,
    severity_for_code,
    status_for_code,
)
from app.guardrails.diet import VALID_DIETS, VALID_DISH_CLASSES, check_diet, normalize_diet
from app.guardrails.injection import (
    SanitizedText,
    detect_injection,
    detect_prompt_attack,
    sanitize_free_text,
    sanitize_restaurant_description,
)
from app.guardrails.input import (
    REDACTED_UNTRUSTED,
    InputGuardVerdict,
    check_chat_message,
    sanitize_tool_payload,
    scrub_untrusted_string,
)
from app.guardrails.output import (
    OutputEvidence,
    OutputGuardVerdict,
    evidence_from_tool_results,
    validate_assistant_output,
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
    "CODE_SEVERITY",
    "CODE_STATUS_MAP",
    "GUARDRAIL_ERROR_CODES",
    "REDACTED_UNTRUSTED",
    "VALID_DIETS",
    "VALID_DISH_CLASSES",
    "DishFacts",
    "InputGuardVerdict",
    "OutputEvidence",
    "OutputGuardVerdict",
    "Severity",
    "check_chat_message",
    "detect_prompt_attack",
    "evidence_from_tool_results",
    "is_guardrail_code",
    "sanitize_tool_payload",
    "scrub_untrusted_string",
    "severity_for_code",
    "validate_assistant_output",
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
