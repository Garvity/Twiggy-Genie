"""Unit tests for the ETA-synchronized lazy order lifecycle simulator."""

from datetime import UTC, datetime, timedelta

import pytest

from app.models import OrderStatus
from app.services.simulator import (
    DEFAULT_ETA_MINUTES,
    can_cancel,
    expected_status,
    reached_transitions,
    resolve_eta_minutes,
    stage_offsets_seconds,
)


def test_default_eta_fallback_matches_10_minute_cadence() -> None:
    placed = datetime(2026, 12, 22, 12, 0, 0, tzinfo=UTC)
    assert resolve_eta_minutes(None) == DEFAULT_ETA_MINUTES
    assert resolve_eta_minutes(0) == DEFAULT_ETA_MINUTES
    assert resolve_eta_minutes(-5) == DEFAULT_ETA_MINUTES

    assert expected_status(placed, placed) == OrderStatus.PLACED
    assert expected_status(placed, placed + timedelta(seconds=29)) == OrderStatus.PLACED
    assert expected_status(placed, placed + timedelta(seconds=30)) == OrderStatus.ACCEPTED
    assert expected_status(placed, placed + timedelta(seconds=90)) == OrderStatus.PREPARING
    assert expected_status(placed, placed + timedelta(seconds=300)) == OrderStatus.OUT_FOR_DELIVERY
    assert expected_status(placed, placed + timedelta(seconds=600)) == OrderStatus.DELIVERED
    assert expected_status(placed, placed + timedelta(hours=2)) == OrderStatus.DELIVERED


@pytest.mark.parametrize("eta_minutes", [20, 30, 45])
def test_delivery_matches_calculated_eta_at_sim_speed_1(eta_minutes: int) -> None:
    placed = datetime(2026, 12, 27, 12, 0, 0, tzinfo=UTC)
    total_sec = eta_minutes * 60

    # Intermediate stages scale proportionally: 0%, 5%, 15%, 50%, 100%.
    assert expected_status(placed, placed, eta_minutes=eta_minutes) == OrderStatus.PLACED
    assert expected_status(
        placed, placed + timedelta(seconds=total_sec * 0.05 - 1), eta_minutes=eta_minutes
    ) == OrderStatus.PLACED
    assert expected_status(
        placed, placed + timedelta(seconds=total_sec * 0.05), eta_minutes=eta_minutes
    ) == OrderStatus.ACCEPTED
    assert expected_status(
        placed, placed + timedelta(seconds=total_sec * 0.15), eta_minutes=eta_minutes
    ) == OrderStatus.PREPARING
    assert expected_status(
        placed, placed + timedelta(seconds=total_sec * 0.50 - 1), eta_minutes=eta_minutes
    ) == OrderStatus.PREPARING
    assert expected_status(
        placed, placed + timedelta(seconds=total_sec * 0.50), eta_minutes=eta_minutes
    ) == OrderStatus.OUT_FOR_DELIVERY
    assert expected_status(
        placed, placed + timedelta(seconds=total_sec - 1), eta_minutes=eta_minutes
    ) == OrderStatus.OUT_FOR_DELIVERY
    assert expected_status(
        placed, placed + timedelta(seconds=total_sec), eta_minutes=eta_minutes
    ) == OrderStatus.DELIVERED

    stages = [
        s
        for s, _ts in reached_transitions(
            placed, placed + timedelta(seconds=total_sec * 0.50 + 1), eta_minutes=eta_minutes
        )
    ]
    assert stages == [
        OrderStatus.PLACED,
        OrderStatus.ACCEPTED,
        OrderStatus.PREPARING,
        OrderStatus.OUT_FOR_DELIVERY,
    ]


@pytest.mark.parametrize(
    ("eta_minutes", "sim_speed", "expected_real_minutes"),
    [
        (20, 1.0, 20.0),
        (30, 1.0, 30.0),
        (45, 1.0, 45.0),
        (30, 2.0, 15.0),
        (30, 3.0, 10.0),
    ],
)
def test_sim_speed_scales_eta_duration(
    eta_minutes: int, sim_speed: float, expected_real_minutes: float
) -> None:
    placed = datetime(2026, 12, 27, 12, 0, 0, tzinfo=UTC)
    real_seconds = expected_real_minutes * 60.0

    assert (
        expected_status(
            placed,
            placed + timedelta(seconds=real_seconds - 1),
            eta_minutes=eta_minutes,
            sim_speed=sim_speed,
        )
        == OrderStatus.OUT_FOR_DELIVERY
    )
    assert (
        expected_status(
            placed,
            placed + timedelta(seconds=real_seconds),
            eta_minutes=eta_minutes,
            sim_speed=sim_speed,
        )
        == OrderStatus.DELIVERED
    )


def test_different_orders_follow_independent_etas() -> None:
    placed = datetime(2026, 12, 27, 12, 0, 0, tzinfo=UTC)
    check_at = placed + timedelta(minutes=25)

    # 20m order is DELIVERED while 45m order is OUT_FOR_DELIVERY at t=25m.
    assert expected_status(placed, check_at, eta_minutes=20) == OrderStatus.DELIVERED
    assert expected_status(placed, check_at, eta_minutes=45) == OrderStatus.OUT_FOR_DELIVERY

    # Repeated queries return identical transition timestamps (monotonic/deterministic).
    t1 = reached_transitions(placed, check_at, eta_minutes=30)
    t2 = reached_transitions(placed, check_at, eta_minutes=30)
    assert t1 == t2

    offsets = dict(stage_offsets_seconds(30))
    assert offsets[OrderStatus.DELIVERED] == 1800.0
    assert offsets[OrderStatus.OUT_FOR_DELIVERY] == 900.0


def test_can_cancel_rules() -> None:
    assert can_cancel(OrderStatus.PLACED) is True
    assert can_cancel(OrderStatus.ACCEPTED) is True
    # Cancellation closes once preparation starts.
    assert can_cancel(OrderStatus.PREPARING) is False
    assert can_cancel(OrderStatus.OUT_FOR_DELIVERY) is False
    assert can_cancel(OrderStatus.DELIVERED) is False
    assert can_cancel(OrderStatus.CANCELLED) is False
    assert can_cancel("UNKNOWN") is False
