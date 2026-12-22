"""Unit tests for the lazy deterministic order lifecycle simulator."""

from datetime import UTC, datetime, timedelta

from app.models import OrderStatus
from app.services.simulator import can_cancel, expected_status, reached_transitions


def test_lifecycle_transitions_with_fake_clock() -> None:
    placed = datetime(2026, 12, 22, 12, 0, 0, tzinfo=UTC)

    assert expected_status(placed, placed) == OrderStatus.PLACED
    assert expected_status(placed, placed + timedelta(seconds=29)) == OrderStatus.PLACED
    assert expected_status(placed, placed + timedelta(seconds=30)) == OrderStatus.ACCEPTED
    assert expected_status(placed, placed + timedelta(seconds=90)) == OrderStatus.PREPARING
    assert expected_status(placed, placed + timedelta(seconds=300)) == OrderStatus.OUT_FOR_DELIVERY
    assert expected_status(placed, placed + timedelta(seconds=600)) == OrderStatus.DELIVERED
    assert expected_status(placed, placed + timedelta(hours=2)) == OrderStatus.DELIVERED

    stages = [s for s, _ts in reached_transitions(placed, placed + timedelta(seconds=305))]
    assert stages == [
        OrderStatus.PLACED,
        OrderStatus.ACCEPTED,
        OrderStatus.PREPARING,
        OrderStatus.OUT_FOR_DELIVERY,
    ]


def test_sim_speed_scales_transitions() -> None:
    placed = datetime(2026, 12, 22, 12, 0, 0, tzinfo=UTC)
    # At 10x speed, DELIVERED (600s) is reached in 60s.
    assert expected_status(placed, placed + timedelta(seconds=3), sim_speed=10.0) == (
        OrderStatus.ACCEPTED
    )
    assert expected_status(placed, placed + timedelta(seconds=60), sim_speed=10.0) == (
        OrderStatus.DELIVERED
    )


def test_can_cancel_rules() -> None:
    assert can_cancel(OrderStatus.PLACED) is True
    assert can_cancel(OrderStatus.ACCEPTED) is True
    assert can_cancel(OrderStatus.PREPARING) is True
    assert can_cancel(OrderStatus.OUT_FOR_DELIVERY) is False
    assert can_cancel(OrderStatus.DELIVERED) is False
    assert can_cancel(OrderStatus.CANCELLED) is False
    assert can_cancel("UNKNOWN") is False
