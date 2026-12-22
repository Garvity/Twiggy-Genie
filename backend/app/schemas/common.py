"""Shared Pydantic helpers, error models, and paise/rupee conversions."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pydantic import BaseModel, Field


def paise_to_rupees(paise: int) -> float:
    """Convert whole integer paise to rupees rounded to 2 decimal places."""
    return float((Decimal(paise) / Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def rupees_to_paise(rupees: int | float | Decimal) -> int:
    """Convert rupees to whole integer paise without binary float drift."""
    return int((Decimal(str(rupees)) * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorEnvelope(BaseModel):
    error: ErrorDetail
