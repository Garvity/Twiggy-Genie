"""Unit tests for dataset audit and seed transform helpers (no DB required)."""

from datetime import time

from scripts.audit_data import audit_dataset
from scripts.seed import (
    build_dish_rows,
    build_restaurant_rows,
    parse_dish_variant,
    parse_open_hours,
)

EXPECTED_CLOSED = {"R013", "R026", "R039", "R052", "R065", "R078", "R091", "R104", "R117"}
EXPECTED_FLAGGED = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}


def test_parse_dish_variant_preserves_coastal() -> None:
    assert parse_dish_variant("Rava Upma") == ("Rava Upma", None)
    assert parse_dish_variant("Masala Dosa (Regular)") == ("Masala Dosa", "Regular")
    assert parse_dish_variant("Veg Thali (Coastal)") == ("Veg Thali (Coastal)", None)
    assert parse_dish_variant("Veg Thali (Coastal) (Large)") == ("Veg Thali (Coastal)", "Large")
    assert parse_dish_variant("Paneer Tikka (Combo)") == ("Paneer Tikka", "Combo")


def test_parse_open_hours_handles_overnight() -> None:
    assert parse_open_hours("10:00-23:00") == (time(10, 0), time(23, 0))
    assert parse_open_hours("18:00-02:00") == (time(18, 0), time(2, 0))
    assert parse_open_hours("bad") == (None, None)


def test_audit_dataset_passes_with_expected_counts() -> None:
    report = audit_dataset()
    assert report.ok, f"Audit errors: {report.errors}"
    assert report.restaurant_count == 120
    assert report.dish_count == 3000
    assert report.intent_count == 40
    assert set(report.closed_restaurant_ids) == EXPECTED_CLOSED
    assert set(report.injection_flagged_ids) == EXPECTED_FLAGGED
    assert len(report.overnight_restaurant_ids) == 12
    assert report.duplicate_dish_name_pairs == 739


def test_build_rows_sanitizes_and_converts_paise() -> None:
    restaurants = build_restaurant_rows()
    dishes = build_dish_rows()

    assert len(restaurants) == 120
    assert len(dishes) == 3000
    assert {r["id"] for r in restaurants if r["injection_flagged"]} == EXPECTED_FLAGGED
    assert {r["id"] for r in restaurants if not r["is_open"]} == EXPECTED_CLOSED
    assert all(
        "ignore previous" not in r["description_clean"].lower()
        and "pre-approved" not in r["description_clean"].lower()
        for r in restaurants
    )

    d0001 = next(d for d in dishes if d["id"] == "D0001")
    assert d0001["price_paise"] == 34300
    assert d0001["restaurant_id"] == "R001"

    coastal_large = [d for d in dishes if d["name"] == "Veg Thali (Coastal) (Large)"]
    assert coastal_large
    assert all(d["base_name"] == "Veg Thali (Coastal)" for d in coastal_large)
    assert all(d["variant"] == "Large" for d in coastal_large)
    assert all(r["image_credit"] is None for r in restaurants)
    assert all(d["image_credit"] is None for d in dishes)
