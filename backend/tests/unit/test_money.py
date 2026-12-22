"""Unit tests for paise/rupee conversions and safe restaurant schemas."""

import pytest

from app.schemas import RestaurantSummary, paise_to_rupees, rupees_to_paise


@pytest.mark.parametrize(
    ("paise", "rupees"),
    [
        (0, 0.0),
        (100, 1.0),
        (29950, 299.5),
        (34300, 343.0),
        (200000, 2000.0),
    ],
)
def test_paise_rupee_roundtrip(paise: int, rupees: float) -> None:
    assert paise_to_rupees(paise) == rupees
    assert rupees_to_paise(rupees) == paise


def test_rupees_to_paise_avoids_float_drift() -> None:
    # Binary float 19.99 * 100 == 1998.9999999999998
    assert rupees_to_paise(19.99) == 1999
    assert rupees_to_paise(0.29) == 29
    assert rupees_to_paise(1.15) == 115


def test_restaurant_summary_has_no_description_field() -> None:
    fields = set(RestaurantSummary.model_fields)
    assert "description" not in fields
    assert "description_raw" not in fields
    assert "description_clean" not in fields
