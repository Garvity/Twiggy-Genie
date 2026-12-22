"""Frozen value objects shared by all pure guardrail functions."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time
from typing import Any

from app.guardrails.codes import ErrorCode


@dataclass(frozen=True, slots=True)
class UserFacts:
    diet: str = "veg"
    allergens: tuple[str, ...] = ()
    default_budget_paise: int = 50_000


@dataclass(frozen=True, slots=True)
class DishFacts:
    id: str
    name: str
    diet_class: str
    jain_friendly: bool = False
    allergens: tuple[str, ...] = ()
    price_paise: int = 0
    available: bool = True


@dataclass(frozen=True, slots=True)
class RestaurantFacts:
    id: str
    is_open: bool = True
    open_time: time | None = None
    close_time: time | None = None


@dataclass(frozen=True, slots=True)
class Verdict:
    allowed: bool
    code: ErrorCode | None = None
    reason: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def ok(cls) -> Verdict:
        return cls(allowed=True)

    @classmethod
    def deny(
        cls,
        code: ErrorCode,
        reason: str,
        details: dict[str, Any] | None = None,
    ) -> Verdict:
        return cls(allowed=False, code=code, reason=reason, details=details or {})
