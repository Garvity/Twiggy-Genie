"""Allergen normalization, alias resolution, name-keyword defense, and conflict checks."""

from __future__ import annotations

import re
from collections.abc import Iterable

from app.guardrails.codes import ErrorCode
from app.guardrails.types import DishFacts, UserFacts, Verdict

CANONICAL_ALLERGENS: frozenset[str] = frozenset(
    {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}
)

ALLERGEN_ALIASES: dict[str, str] = {
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "egg": "egg",
    "eggs": "egg",
    "gluten": "gluten",
    "wheat": "gluten",
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "shellfish": "shellfish",
    "crustacean": "shellfish",
    "crustaceans": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "tree_nut": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "treenut": "tree_nut",
    "nut": "tree_nut",
    "nuts": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "pistachios": "tree_nut",
}

# Defense-in-depth keywords scanned against dish names (word boundaries prevent
# false hits such as "eggplant").
_NAME_KEYWORDS: dict[str, tuple[str, ...]] = {
    "peanut": ("peanut", "peanuts", "groundnut", "groundnuts", "moongphali"),
    "shellfish": ("prawn", "prawns", "shrimp", "crab", "lobster", "shellfish"),
    "egg": ("egg", "eggs", "omelette", "omelet", "anda"),
    "dairy": ("paneer", "cheese", "milk", "cream", "curd", "yogurt", "malai", "ghee"),
    "tree_nut": ("almond", "almonds", "cashew", "cashews", "walnut", "pistachio", "badam", "kaju"),
    "soy": ("soy", "soya", "tofu", "soybean"),
    "gluten": ("wheat", "maida", "gluten", "barley", "rye"),
}

_NAME_PATTERNS: dict[str, re.Pattern[str]] = {
    allergen: re.compile(
        r"\b(?:" + "|".join(re.escape(term) for term in terms) + r")\b",
        re.IGNORECASE,
    )
    for allergen, terms in _NAME_KEYWORDS.items()
}


def normalize_allergen(raw: str) -> str:
    """Normalize an allergen string to its canonical token when known."""
    cleaned = raw.strip().lower().replace("-", "_")
    if cleaned in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[cleaned]
    spaced = cleaned.replace("_", " ")
    if spaced in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[spaced]
    return cleaned


def normalize_allergens(raw_items: Iterable[str]) -> tuple[str, ...]:
    """Return sorted unique normalized allergen tokens."""
    return tuple(sorted({normalize_allergen(item) for item in raw_items if item and item.strip()}))


def detect_allergens_in_name(dish_name: str) -> frozenset[str]:
    """Scan a dish name for known allergen keywords."""
    found: set[str] = set()
    for allergen, pattern in _NAME_PATTERNS.items():
        if pattern.search(dish_name):
            found.add(allergen)
    return frozenset(found)


def check_allergens(user: UserFacts, dish: DishFacts) -> Verdict:
    """Reject a dish if declared allergens or dish-name keywords conflict with user profile."""
    user_allergens = set(normalize_allergens(user.allergens))
    if not user_allergens:
        return Verdict.ok()

    declared = set(normalize_allergens(dish.allergens))
    in_name = detect_allergens_in_name(dish.name)
    dish_allergens = declared | in_name

    conflicts = sorted(user_allergens & dish_allergens)
    if conflicts:
        source = "declared" if (user_allergens & declared) else "dish_name"
        return Verdict.deny(
            ErrorCode.ALLERGEN_CONFLICT,
            f"{dish.name} may contain blocked allergen(s): {', '.join(conflicts)}.",
            details={
                "dish_id": dish.id,
                "conflicts": conflicts,
                "source": source,
            },
        )
    return Verdict.ok()
