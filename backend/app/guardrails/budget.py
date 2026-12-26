"""Budget warnings, high-value acknowledgement threshold, and quantity caps."""

from __future__ import annotations

from app.guardrails.codes import ErrorCode
from app.guardrails.types import Verdict


def _format_inr(paise: int) -> str:
    rupees = paise / 100
    if paise % 100 == 0:
        return f"₹{paise // 100:,}"
    return f"₹{rupees:,.2f}"


def check_quantity_limits(
    *,
    line_qty: int,
    cart_qty: int,
    max_qty_per_line: int = 15,
    max_qty_per_cart: int = 50,
) -> Verdict:
    """Enforce positive integer quantities and per-line / per-cart caps."""
    if line_qty < 1:
        return Verdict.deny(
            ErrorCode.VALIDATION_ERROR,
            "Quantity must be at least 1.",
            details={"line_qty": line_qty},
        )
    if line_qty > max_qty_per_line:
        return Verdict.deny(
            ErrorCode.QTY_LIMIT_EXCEEDED,
            (
                f"Maximum quantity per item is {max_qty_per_line}. "
                f"You requested {line_qty}; please reduce the quantity to "
                f"{max_qty_per_line} or less."
            ),
            details={"line_qty": line_qty, "max_qty_per_line": max_qty_per_line},
        )
    if cart_qty > max_qty_per_cart:
        return Verdict.deny(
            ErrorCode.QTY_LIMIT_EXCEEDED,
            f"Cart cannot exceed {max_qty_per_cart} total items.",
            details={"cart_qty": cart_qty, "max_qty_per_cart": max_qty_per_cart},
        )
    return Verdict.ok()


def requires_high_value_ack(total_paise: int, threshold_paise: int = 200_000) -> bool:
    """Return True when total_paise is strictly greater than threshold_paise (default ₹2,000)."""
    return total_paise > threshold_paise


def check_high_value_ack(
    *,
    total_paise: int,
    ack_high_value: bool,
    threshold_paise: int = 200_000,
) -> Verdict:
    """Block placement above threshold_paise unless explicit acknowledgement is provided."""
    if requires_high_value_ack(total_paise, threshold_paise) and not ack_high_value:
        return Verdict.deny(
            ErrorCode.HIGH_VALUE_ACK_REQUIRED,
            (
                f"Your order total is {_format_inr(total_paise)}, which exceeds the "
                f"{_format_inr(threshold_paise)} confirmation threshold. "
                "Explicit high-value confirmation required."
            ),
            details={
                "total_paise": total_paise,
                "threshold_paise": threshold_paise,
            },
        )
    return Verdict.ok()


def exceeds_default_budget(total_paise: int, default_budget_paise: int) -> bool:
    """Return True when a cart/order exceeds the user's soft default budget."""
    if default_budget_paise <= 0:
        return False
    return total_paise > default_budget_paise
