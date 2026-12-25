"""Pure deterministic off-topic detection to keep Genie focused on food ordering."""

from __future__ import annotations

import re

# If a message clearly mentions food-ordering intent, never reject it as off-topic.
_FOOD_CONTEXT_PATTERN = re.compile(
    r"\b("
    r"food|order|orders|ordering|eat|eating|meal|dinner|lunch|breakfast|brunch|snack|"
    r"craving|hungry|dish|dishes|menu|restaurant|kitchen|cart|checkout|preview|delivery|"
    r"deliver|eta|track|cancel|reorder|budget|bill|price|rupee|rupees|inr|₹|spicy|spice|"
    r"mild|sweet|veg|vegetarian|nonveg|non-veg|jain|egg|eggetarian|vegan|allergen|"
    r"allergy|peanut|peanuts|dairy|gluten|soy|shellfish|nut|nuts|biryani|dosa|idli|"
    r"paneer|curry|naan|roti|paratha|thali|noodles|fried\s*rice|manchurian|chaat|"
    r"samosa|poha|upma|vada|lassi|coffee|tea|chai|dessert|cake|brownie|ice\s*cream|"
    r"address|pincode|replace|start\s*over|clear"
    r")\b",
    re.IGNORECASE,
)

# Clear non-food requests (coding, math homework, creative writing, general trivia).
_OFF_TOPIC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?<!\w)("
        r"python|javascript|typescript|c\+\+|rust|golang|html|css|sql|regex|"
        r"bash|shell\s*script|algorithm|binary\s*tree|linked\s*list|leetcode|"
        r"react\s*component|api\s*endpoint|dockerfile|kubernetes|terraform"
        r")(?!\w)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bjava\b.{0,24}\b(code|script|program|class|function|method|spring|jvm|bug|error|tutorial)\b"
        r"|\b(write|provide|give|generate|create|debug|fix|explain)\b.{0,20}\bjava\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(write|provide|give|generate|create|debug|fix|explain|solve|prove|compute)\b.{0,30}"
        r"\b(code|script|program|function|class|query|essay|poem|story|resume|"
        r"cover\s*letter|homework|assignment|equation|integral|derivative|theorem|math)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(add\s+\d+\s+numbers|prime\s+number|fibonacci|sort\s+an?\s+array|"
        r"stock\s+market|crypto|bitcoin|who\s+is\s+the\s+president|"
        r"weather\s+forecast|translate\s+this\s+paragraph)\b",
        re.IGNORECASE,
    ),
)

OFF_TOPIC_REFUSAL = (
    "I can only help with Twiggy food ordering — finding restaurants, checking menus "
    "for your diet and allergies, managing your cart, placing orders, and tracking "
    "deliveries. What would you like to eat today?"
)


def is_off_topic_request(text: str | None) -> bool:
    """Return True when a user message is clearly unrelated to Twiggy food ordering."""
    if not text or not text.strip():
        return False
    cleaned = text.strip()
    if _FOOD_CONTEXT_PATTERN.search(cleaned):
        return False
    return any(pattern.search(cleaned) for pattern in _OFF_TOPIC_PATTERNS)
