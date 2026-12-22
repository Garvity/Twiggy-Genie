"""Cart request and response schemas (REST speaks paise)."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class CartAddRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    qty: int = Field(default=1, ge=1)
    mode: Literal["add", "set"] = "add"
    replace_cart: bool = False


class CartLineOut(BaseModel):
    dish_id: str
    name: str
    diet_class: str
    jain_friendly: bool
    allergens: list[str]
    unit_price_paise: int
    qty: int
    line_total_paise: int
    prep_minutes: int
    available: bool
    image_url: str | None = None


class CartOut(BaseModel):
    cart_id: uuid.UUID | None = None
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    restaurant_is_open: bool | None = None
    items: list[CartLineOut] = Field(default_factory=list)
    item_count: int = 0
    subtotal_paise: int = 0
    delivery_fee_paise: int = 0
    discount_paise: int = 0
    total_paise: int = 0
    eta_minutes: int | None = None
    exceeds_budget: bool = False
    requires_high_value_ack: bool = False
    warnings: list[str] = Field(default_factory=list)
