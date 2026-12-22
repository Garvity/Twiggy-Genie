"""Order preview, placement, tracking, and cancellation schemas (REST speaks paise)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.cart import CartLineOut


class OrderPreviewOut(BaseModel):
    confirmation_id: uuid.UUID
    cart_id: uuid.UUID
    restaurant_id: str
    restaurant_name: str
    items: list[CartLineOut]
    subtotal_paise: int
    delivery_fee_paise: int = 0
    discount_paise: int = 0
    total_paise: int
    eta_minutes: int
    address_snapshot: dict[str, Any]
    requires_ack: bool
    exceeds_budget: bool
    warnings: list[str] = Field(default_factory=list)
    expires_at: datetime


class PlaceOrderRequest(BaseModel):
    confirmation_id: uuid.UUID
    ack_high_value: bool = False
    idempotency_key: str | None = Field(default=None, max_length=80)


class OrderItemOut(BaseModel):
    dish_id: str
    name: str
    unit_price_paise: int
    qty: int
    line_total_paise: int


class OrderEventOut(BaseModel):
    status: str
    at: datetime


class OrderOut(BaseModel):
    id: uuid.UUID
    restaurant_id: str
    restaurant_name: str | None = None
    confirmation_id: uuid.UUID
    status: str
    subtotal_paise: int
    delivery_fee_paise: int
    discount_paise: int
    total_paise: int
    eta_minutes: int
    address_snapshot: dict[str, Any]
    placed_at: datetime
    cancelled_at: datetime | None = None
    items: list[OrderItemOut] = Field(default_factory=list)
    events: list[OrderEventOut] = Field(default_factory=list)


class CancelOrderOut(BaseModel):
    id: uuid.UUID
    status: str
    cancelled_at: datetime
    message: str
