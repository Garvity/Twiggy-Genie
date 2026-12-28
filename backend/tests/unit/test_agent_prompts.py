"""Unit tests for the Genie system prompt's ambiguous-dish disambiguation rules."""

from __future__ import annotations

import re

from app.agent.prompts import SYSTEM_PROMPT, build_system_message


def _prompt() -> str:
    """System prompt with wrapped lines flattened, so phrases can match across breaks."""
    text = build_system_message(
        diet="veg",
        allergens=["peanut"],
        city="Bengaluru",
        budget_inr=400,
        memories=[],
    )
    return re.sub(r"\s+", " ", text)


def test_prompt_asks_which_restaurant_when_a_dish_exists_at_several() -> None:
    section = _prompt().lower()
    assert "more than one restaurant" in section
    # The rule must require a clarifying question instead of guessing.
    assert "ambiguous" in section
    assert "do not guess and do not call" in section
    # It must name the candidates and surface the highest-rated option.
    assert "highest rated" in section
    assert "which one should i add" in section


def test_prompt_does_not_ask_when_all_matches_come_from_one_restaurant() -> None:
    section = _prompt().lower()
    assert "comes from the same restaurant" in section
    assert "add it right away without asking" in section
    # Variants of one dish at a single kitchen are still unambiguous.
    assert "half/full" in section


def test_prompt_skips_the_question_when_the_user_names_the_restaurant() -> None:
    section = _prompt().lower()
    assert "if the user already named the restaurant" in section
    assert "never re-ask" in section


def test_rule_applies_to_every_dish_and_cuisine_not_just_the_example() -> None:
    section = _prompt().lower()
    assert "applies to any dish and any" in section
    assert "this same rule applies to every dish name" in section
    assert "never silently pick the first search result" in section


def test_base_system_prompt_contains_the_rule() -> None:
    assert "Same dish name available at MORE THAN ONE restaurant" in SYSTEM_PROMPT
