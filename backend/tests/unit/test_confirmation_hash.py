"""Unit tests for deterministic confirmation cart hashing."""

from app.services.confirmation_service import compute_cart_hash


def test_cart_hash_is_order_independent_and_sensitive_to_changes() -> None:
    addr = {"address": "MG Road", "lat": 12.97, "lng": 77.59, "city": "Bengaluru"}
    h1 = compute_cart_hash(
        restaurant_id="R001",
        items=[("D0001", 2, 34300), ("D0005", 1, 28600)],
        address_snapshot=addr,
    )
    h2 = compute_cart_hash(
        restaurant_id="R001",
        items=[("D0005", 1, 28600), ("D0001", 2, 34300)],
        address_snapshot=addr,
    )
    assert h1 == h2

    # Qty change -> different hash
    assert (
        compute_cart_hash(
            restaurant_id="R001",
            items=[("D0001", 3, 34300), ("D0005", 1, 28600)],
            address_snapshot=addr,
        )
        != h1
    )
    # Price change -> different hash
    assert (
        compute_cart_hash(
            restaurant_id="R001",
            items=[("D0001", 2, 35000), ("D0005", 1, 28600)],
            address_snapshot=addr,
        )
        != h1
    )
    # Address change -> different hash
    assert (
        compute_cart_hash(
            restaurant_id="R001",
            items=[("D0001", 2, 34300), ("D0005", 1, 28600)],
            address_snapshot={**addr, "address": "221B Baker Street"},
        )
        != h1
    )
    # Restaurant change -> different hash
    assert (
        compute_cart_hash(
            restaurant_id="R002",
            items=[("D0001", 2, 34300), ("D0005", 1, 28600)],
            address_snapshot=addr,
        )
        != h1
    )
