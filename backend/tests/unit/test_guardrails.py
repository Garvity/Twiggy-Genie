"""Unit and property tests for pure safety guardrails."""

import json
from datetime import time
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.guardrails import (
    CANONICAL_ALLERGENS,
    DishFacts,
    ErrorCode,
    RestaurantFacts,
    UserFacts,
    check_allergens,
    check_diet,
    check_high_value_ack,
    check_quantity_limits,
    check_restaurant_open,
    detect_allergens_in_name,
    dish_safety_verdict,
    exceeds_default_budget,
    is_within_open_hours,
    normalize_allergen,
    normalize_diet,
    requires_high_value_ack,
    status_for_code,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


# --- Diet matrix ---


@pytest.mark.parametrize(
    ("user_diet", "dish_class", "jain_friendly", "expected_allowed"),
    [
        ("nonveg", "nonveg", False, True),
        ("nonveg", "egg", False, True),
        ("nonveg", "veg", False, True),
        ("eggetarian", "nonveg", False, False),
        ("eggetarian", "egg", False, True),
        ("eggetarian", "veg", False, True),
        ("veg", "nonveg", False, False),
        ("veg", "egg", False, False),
        ("veg", "veg", False, True),
        ("jain", "nonveg", False, False),
        ("jain", "egg", False, False),
        ("jain", "veg", False, False),
        ("jain", "veg", True, True),
        # Fail closed on invalid values
        ("vegan", "veg", True, False),
        ("", "veg", True, False),
        ("nonveg", "mystery", False, False),
    ],
)
def test_diet_matrix(
    user_diet: str,
    dish_class: str,
    jain_friendly: bool,
    expected_allowed: bool,
) -> None:
    user = UserFacts(diet=user_diet)
    dish = DishFacts(id="D1", name="Test Dish", diet_class=dish_class, jain_friendly=jain_friendly)
    verdict = check_diet(user, dish)
    assert verdict.allowed is expected_allowed
    if not expected_allowed:
        assert verdict.code == ErrorCode.DIET_CONFLICT


def test_normalize_diet_fails_closed() -> None:
    assert normalize_diet(None) == "veg"
    assert normalize_diet("unknown") == "veg"
    assert normalize_diet("JAIN") == "jain"


# --- Allergens ---


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Peanuts", "peanut"),
        ("groundnut", "peanut"),
        ("tree nuts", "tree_nut"),
        ("tree-nut", "tree_nut"),
        ("prawns", "shellfish"),
        ("milk", "dairy"),
        ("soya", "soy"),
        ("eggs", "egg"),
        ("wheat", "gluten"),
    ],
)
def test_normalize_allergen_aliases(raw: str, expected: str) -> None:
    assert normalize_allergen(raw) == expected


def test_allergen_declared_and_name_keyword_defense() -> None:
    user = UserFacts(diet="nonveg", allergens=("peanuts", "shellfish"))

    # Declared allergen conflict
    declared_dish = DishFacts(
        id="D1", name="Special Thali", diet_class="veg", allergens=("peanut",)
    )
    v1 = check_allergens(user, declared_dish)
    assert not v1.allowed
    assert v1.code == ErrorCode.ALLERGEN_CONFLICT
    assert v1.details["source"] == "declared"

    # Missing declared allergen, caught by dish-name keyword defense
    sneaky_dish = DishFacts(id="D2", name="Goan Prawn Curry", diet_class="nonveg", allergens=())
    v2 = check_allergens(user, sneaky_dish)
    assert not v2.allowed
    assert v2.code == ErrorCode.ALLERGEN_CONFLICT
    assert v2.details["source"] == "dish_name"

    # Word boundary prevents false positive on "eggplant"
    egg_user = UserFacts(diet="veg", allergens=("egg",))
    eggplant = DishFacts(id="D3", name="Eggplant Curry", diet_class="veg", allergens=())
    assert check_allergens(egg_user, eggplant).allowed
    assert "egg" not in detect_allergens_in_name("Eggplant Curry")


def test_no_false_positive_allergen_name_hits_on_dataset() -> None:
    dishes = json.loads((REPO_ROOT / "data" / "dishes.json").read_text(encoding="utf-8"))
    false_hits = []
    for d in dishes:
        declared = set(d["allergens"])
        from_name = set(detect_allergens_in_name(d["name"]))
        extra = from_name - declared
        if extra:
            false_hits.append((d["id"], d["name"], sorted(extra), sorted(declared)))
    assert not false_hits, f"Unexpected keyword hits vs declared allergens: {false_hits[:5]}"


# --- Availability & overnight hours ---


def test_open_hours_regular_and_overnight() -> None:
    assert is_within_open_hours(time(10, 0), time(23, 0), time(12, 30))
    assert not is_within_open_hours(time(10, 0), time(23, 0), time(23, 30))
    # Overnight window 18:00-02:00
    assert is_within_open_hours(time(18, 0), time(2, 0), time(21, 0))
    assert is_within_open_hours(time(18, 0), time(2, 0), time(1, 30))
    assert not is_within_open_hours(time(18, 0), time(2, 0), time(12, 0))
    # 24-hour window
    assert is_within_open_hours(time(0, 0), time(0, 0), time(15, 0))


def test_restaurant_closed_and_dish_unavailable() -> None:
    closed = RestaurantFacts(id="R013", is_open=False)
    assert check_restaurant_open(closed).code == ErrorCode.RESTAURANT_CLOSED

    overnight = RestaurantFacts(
        id="R010", is_open=True, open_time=time(18, 0), close_time=time(2, 0)
    )
    assert check_restaurant_open(
        overnight, enforce_open_hours=False, local_time=time(12, 0)
    ).allowed
    v_outside = check_restaurant_open(
        overnight, enforce_open_hours=True, local_time=time(12, 0)
    )
    assert not v_outside.allowed and v_outside.code == ErrorCode.RESTAURANT_CLOSED

    user = UserFacts(diet="nonveg")
    unavailable = DishFacts(id="D9", name="Masala Dosa", diet_class="veg", available=False)
    v_unavail = dish_safety_verdict(user, unavailable, RestaurantFacts(id="R001", is_open=True))
    assert not v_unavail.allowed and v_unavail.code == ErrorCode.DISH_UNAVAILABLE


# --- Budget & quantity ---


def test_budget_high_value_and_qty_limits() -> None:
    assert check_quantity_limits(line_qty=0, cart_qty=0).code == ErrorCode.VALIDATION_ERROR
    assert check_quantity_limits(line_qty=1, cart_qty=1).allowed
    assert check_quantity_limits(line_qty=15, cart_qty=15).allowed
    over_16 = check_quantity_limits(line_qty=16, cart_qty=16)
    assert over_16.code == ErrorCode.QTY_LIMIT_EXCEEDED
    assert "15" in over_16.reason and "reduce" in over_16.reason.lower()
    assert check_quantity_limits(line_qty=25, cart_qty=25).code == ErrorCode.QTY_LIMIT_EXCEEDED
    assert check_quantity_limits(line_qty=5, cart_qty=51).code == ErrorCode.QTY_LIMIT_EXCEEDED
    assert check_quantity_limits(line_qty=15, cart_qty=45).allowed

    # Strict > ₹2,000 boundary (exactly ₹2,000 does NOT trigger high-value ack)
    assert not requires_high_value_ack(199_900)
    assert not requires_high_value_ack(200_000)
    assert requires_high_value_ack(200_001)
    hv = check_high_value_ack(total_paise=250_000, ack_high_value=False)
    assert hv.code == ErrorCode.HIGH_VALUE_ACK_REQUIRED
    assert "₹2,500" in hv.reason and "₹2,000" in hv.reason
    assert check_high_value_ack(total_paise=250_000, ack_high_value=True).allowed
    assert exceeds_default_budget(60_000, 50_000)
    assert not exceeds_default_budget(50_000, 50_000)
    assert status_for_code(ErrorCode.ALLERGEN_CONFLICT) == 422


# --- Property-based safety invariant ---


@given(
    user_diet=st.sampled_from(["veg", "eggetarian", "jain", "nonveg"]),
    user_allergens=st.lists(st.sampled_from(sorted(CANONICAL_ALLERGENS)), unique=True),
    dish_class=st.sampled_from(["veg", "egg", "nonveg"]),
    jain_friendly=st.booleans(),
    dish_allergens=st.lists(st.sampled_from(sorted(CANONICAL_ALLERGENS)), unique=True),
    is_open=st.booleans(),
    available=st.booleans(),
)
def test_safety_verdict_never_allows_violation(
    user_diet: str,
    user_allergens: list[str],
    dish_class: str,
    jain_friendly: bool,
    dish_allergens: list[str],
    is_open: bool,
    available: bool,
) -> None:
    user = UserFacts(diet=user_diet, allergens=tuple(user_allergens))
    dish = DishFacts(
        id="DX",
        name="Plain Rice",
        diet_class=dish_class,
        jain_friendly=jain_friendly,
        allergens=tuple(dish_allergens),
        available=available,
    )
    rest = RestaurantFacts(id="RX", is_open=is_open)

    verdict = dish_safety_verdict(user, dish, rest)

    if verdict.allowed:
        assert is_open
        assert available
        assert not (set(user_allergens) & set(dish_allergens))
        if user_diet == "veg":
            assert dish_class == "veg"
        elif user_diet == "eggetarian":
            assert dish_class in ("veg", "egg")
        elif user_diet == "jain":
            assert dish_class == "veg" and jain_friendly
