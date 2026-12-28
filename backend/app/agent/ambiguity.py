"""Deterministic guard for adds to a dish name shown at several restaurants.

Asking the model to "check whether the dish is ambiguous" is not reliable on its own,
so this module inspects the conversation's own search/menu results and blocks an
`add_to_cart` call when the same dish name was offered by two or more restaurants
and the user's latest message does not pick one.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

# Tool results that list dishes with their restaurant.
DISH_TOOL_NAMES = ("search_restaurants", "get_menu")

# Ways a user can delegate the choice back to Genie.
_HIGHEST_PHRASES = (
    "highest rated",
    "highest-rated",
    "highest rating",
    "top rated",
    "top-rated",
    "best rated",
    "best-rated",
    "best rating",
    "highest",
    "jo sabse zyada",
    "sabse zyada rating",
)

_WHITESPACE_RE = re.compile(r"\s+")
_NON_WORD_RE = re.compile(r"[^a-z0-9\s]+")

# Ordinal replies ("the first one", "option 2", "#1") resolve against the order the
# user actually saw in Genie's previous message.
_ORDINAL_WORDS = {
    "first": 1,
    "1st": 1,
    "second": 2,
    "2nd": 2,
    "third": 3,
    "3rd": 3,
    "fourth": 4,
    "4th": 4,
    "fifth": 5,
    "5th": 5,
    "sixth": 6,
    "6th": 6,
}
_ORDINAL_WORD_RE = re.compile(r"\b(" + "|".join(_ORDINAL_WORDS) + r")\b")
_ORDINAL_LABELLED_RE = re.compile(r"(?:#|option\s+|number\s+|no\.?\s*)(\d{1,2})\b")
_BARE_CHOICE_RE = re.compile(r"^(?:the\s+|option\s+|no\.?\s*|number\s*)?(\d{1,2})(?:\s+one)?$")


@dataclass(frozen=True, slots=True)
class DishOption:
    """One restaurant's offering of a dish name."""

    dish_id: str
    restaurant_id: str
    restaurant_name: str
    restaurant_rating: float | None
    price_inr: float | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "dish_id": self.dish_id,
            "restaurant_id": self.restaurant_id,
            "restaurant_name": self.restaurant_name,
            "restaurant_rating": self.restaurant_rating,
            "price_inr": self.price_inr,
        }


def normalize_dish_name(name: str) -> str:
    """Fold case, punctuation, and spacing so variants of a name group together."""
    cleaned = _NON_WORD_RE.sub(" ", name.lower())
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def _normalize_text(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text.lower()).strip()


def _option_from_raw(
    raw_dish: Any,
    restaurant: dict[str, Any],
    fallback_restaurant_id: str | None = None,
) -> DishOption | None:
    if not isinstance(raw_dish, dict):
        return None
    dish_id = raw_dish.get("id")
    if not isinstance(dish_id, str) or not dish_id.strip():
        return None
    restaurant_id = str(
        raw_dish.get("restaurant_id") or restaurant.get("id") or fallback_restaurant_id or ""
    )
    rating = restaurant.get("rating")
    price = raw_dish.get("price_inr")
    if price is None and isinstance(raw_dish.get("price_paise"), (int, float)):
        price = float(raw_dish["price_paise"]) / 100
    return DishOption(
        dish_id=dish_id.strip(),
        restaurant_id=restaurant_id,
        restaurant_name=str(restaurant.get("name") or ""),
        restaurant_rating=float(rating) if isinstance(rating, (int, float)) else None,
        price_inr=float(price) if isinstance(price, (int, float)) else None,
    )


def _collect_from_payload(
    index: dict[str, dict[str, DishOption]],
    tool_name: str,
    payload: Any,
) -> None:
    if not isinstance(payload, dict) or "error" in payload:
        return
    restaurants: list[tuple[dict[str, Any], list[Any]]] = []
    if tool_name == "search_restaurants" and isinstance(payload.get("results"), list):
        for item in payload["results"]:
            if not isinstance(item, dict):
                continue
            restaurant = item.get("restaurant")
            dishes = item.get("matching_dishes")
            if isinstance(restaurant, dict) and isinstance(dishes, list):
                restaurants.append((restaurant, dishes))
    elif tool_name == "get_menu" and isinstance(payload.get("dishes"), list):
        restaurant = payload.get("restaurant")
        if isinstance(restaurant, dict):
            restaurants.append((restaurant, payload["dishes"]))

    for restaurant, dishes in restaurants:
        for raw_dish in dishes:
            option = _option_from_raw(raw_dish, restaurant)
            if option is None:
                continue
            name = raw_dish.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            bucket = index.setdefault(normalize_dish_name(name), {})
            # Keep one option per dish_id; later identical results are idempotent.
            bucket.setdefault(option.dish_id, option)


def collect_shown_dishes(
    messages: Sequence[BaseMessage],
) -> dict[str, dict[str, DishOption]]:
    """Index every dish already shown to the user as name -> {dish_id: option}."""
    index: dict[str, dict[str, DishOption]] = {}
    for message in messages:
        if not isinstance(message, ToolMessage):
            continue
        if message.name not in DISH_TOOL_NAMES:
            continue
        content = message.content
        if not isinstance(content, str):
            continue
        try:
            payload = json.loads(content)
        except (TypeError, ValueError):
            continue
        _collect_from_payload(index, message.name, payload)
    return index


def last_user_text(messages: Sequence[BaseMessage]) -> str:
    """Return the most recent human message text (empty when there is none)."""
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            content = message.content
            return content if isinstance(content, str) else ""
    return ""


def _restaurant_tokens(name: str) -> set[str]:
    return {token for token in _normalize_text(name).split() if token}


def _matches_restaurant_name(user_text: str, name: str) -> bool:
    """True when the message names this restaurant, allowing a shortened form.

    "from Tadka Cafe" must match "Tadka Cafe 73": the numeric branch suffix is
    optional and word order does not matter. Every non-numeric word of the
    restaurant name still has to be present, so a generic word never matches.
    """
    normalized = _normalize_text(name)
    if not normalized:
        return False
    if normalized in user_text:
        return True
    core = {token for token in _restaurant_tokens(name) if not token.isdigit()}
    if not core:
        return False
    return core <= set(user_text.split())


def _matched_restaurants(
    user_text: str,
    options: Sequence[DishOption],
) -> set[str]:
    """Restaurant ids the message refers to.

    An exact full-name match always wins; the relaxed word-match is only used when
    the full name matched nobody (so "Tadka Cafe 74" does not also match
    "Tadka Cafe 73" through their shared words).
    """
    text = _normalize_text(user_text)
    if not text:
        return set()
    exact = {
        option.restaurant_id
        for option in options
        if _normalize_text(option.restaurant_name)
        and _normalize_text(option.restaurant_name) in text
    }
    if exact:
        return exact
    return {
        option.restaurant_id
        for option in options
        if _matches_restaurant_name(text, option.restaurant_name)
    }


def _asked_for_highest(user_text: str) -> bool:
    text = _normalize_text(user_text)
    return any(phrase in text for phrase in _HIGHEST_PHRASES)


def _ordinal_choice(user_text: str) -> int | None:
    """Return 1-based option index when the reply picks by position, else None."""
    text = _normalize_text(user_text)
    if not text:
        return None
    words = text.split()
    # A long message is a new request, not a one-word pick.
    if len(words) > 6:
        return None
    word_match = _ORDINAL_WORD_RE.search(text)
    if word_match:
        return _ORDINAL_WORDS[word_match.group(1)]
    labelled = _ORDINAL_LABELLED_RE.search(text)
    if labelled:
        return int(labelled.group(1))
    bare = _BARE_CHOICE_RE.match(text)
    if bare:
        return int(bare.group(1))
    return None


def _last_assistant_text(messages: Sequence[BaseMessage]) -> str:
    """Text of the assistant reply that immediately precedes the latest user message."""
    seen_user = False
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            seen_user = True
            continue
        if not seen_user:
            continue
        if isinstance(message, AIMessage):
            content = message.content
            if isinstance(content, str) and content.strip():
                return content
    return ""


def _options_in_user_order(
    options: Sequence[DishOption],
    messages: Sequence[BaseMessage],
) -> list[DishOption]:
    """Order options the way the user saw them, falling back to the given order."""
    text = _normalize_text(_last_assistant_text(messages))
    if not text:
        return list(options)
    ranked: list[tuple[int, int, DishOption]] = []
    for position, option in enumerate(options):
        name = _normalize_text(option.restaurant_name)
        found = text.find(name) if name else -1
        # Restaurants not mentioned keep their relative rating order at the end.
        ranked.append((found if found >= 0 else 10**6, position, option))
    if any(found < 10**6 for found, _pos, _opt in ranked):
        ranked.sort(key=lambda entry: (entry[0], entry[1]))
    return [option for _found, _pos, option in ranked]


def _unique_highest(options: Sequence[DishOption]) -> DishOption | None:
    rated = [option for option in options if option.restaurant_rating is not None]
    if len(rated) < 2:
        return None
    rated.sort(key=lambda option: option.restaurant_rating or 0.0, reverse=True)
    if rated[0].restaurant_rating != rated[1].restaurant_rating:
        return rated[0]
    return None


def find_ambiguous_dish_add(
    messages: Sequence[BaseMessage],
    *,
    dish_id: str,
    mode: str = "add",
    qty: int = 1,
    user_text: str | None = None,
) -> dict[str, Any] | None:
    """Return error details when `dish_id` is ambiguous, else None.

    Ambiguous means: the same dish name was shown from two or more different
    restaurants, the call is adding (not removing), the user's latest message does
    not name one of those restaurants, and it did not ask for "the highest rated".
    """
    if not dish_id:
        return None
    if mode == "set" and qty <= 0:
        # Removing a specific line is not the ambiguous-add case.
        return None

    index = collect_shown_dishes(messages)
    dish_name = ""
    target: DishOption | None = None
    for name, options_by_id in index.items():
        if dish_id in options_by_id:
            dish_name = name
            target = options_by_id[dish_id]
            break
    if target is None or not dish_name:
        return None

    options = list(index[dish_name].values())
    restaurant_ids = {option.restaurant_id for option in options}
    if len(restaurant_ids) < 2:
        return None

    text = last_user_text(messages) if user_text is None else user_text
    named_restaurants = _matched_restaurants(text, options)
    if len(named_restaurants) == 1 and target.restaurant_id in named_restaurants:
        return None
    if _asked_for_highest(text):
        # "the highest rated one" resolves only to the unique top option.
        highest_option = _unique_highest(options)
        if highest_option is not None and highest_option.dish_id == target.dish_id:
            return None
    ordinal = _ordinal_choice(text)
    if ordinal is not None:
        seen_order = _options_in_user_order(options, messages)
        if 1 <= ordinal <= len(seen_order):
            if seen_order[ordinal - 1].dish_id == target.dish_id:
                return None

    ordered = sorted(
        options,
        key=lambda option: option.restaurant_rating or 0.0,
        reverse=True,
    )
    highest = _unique_highest(ordered) or ordered[0]
    return {
        "dish_name": dish_name,
        "requested_dish_id": dish_id,
        "options": [option.as_dict() for option in ordered],
        "highest_rated_dish_id": highest.dish_id,
        "highest_rated_restaurant": highest.restaurant_name,
    }
