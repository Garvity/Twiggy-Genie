"""Cart request and response schemas (REST speaks paise)."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class CartAddRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    qty: int = Field(default=1, ge=0)
    mode: Literal["add", "set"] = "add"
    replace_cart: bool = False
    thread_id: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def _validate_qty_for_mode(self) -> CartAddRequest:
        if self.mode == "add" and self.qty < 1:
            raise ValueError("qty must be >= 1 when mode='add'.")
        return self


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
    reset_reason: str | None = None
    existing_items_note: str | None = None
    origin_thread_id: str | None = None
