"""Group-ordering request and response schemas (REST speaks paise)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class GroupOrderItemRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    qty: int = Field(default=1, ge=0)
    mode: Literal["add", "set"] = "add"
    member_user_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _validate_qty_for_mode(self) -> GroupOrderItemRequest:
        if self.mode == "add" and self.qty < 1:
            raise ValueError("qty must be >= 1 when mode='add'.")
        return self


class GroupOrderMemberOut(BaseModel):
    user_id: uuid.UUID
    display_name: str
    role: Literal["owner", "participant"]
    joined_at: datetime
    item_count: int = 0
    subtotal_paise: int = 0
    is_you: bool = False


class GroupOrderContributionOut(BaseModel):
    user_id: uuid.UUID
    display_name: str
    role: Literal["owner", "participant"]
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
    can_edit: bool = False
    is_you: bool = False


class GroupOrderDishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    diet_class: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price_paise: int
    prep_minutes: int
    rating: float
    available: bool
    image_url: str | None = None


class GroupOrderOut(BaseModel):
    id: uuid.UUID
    status: Literal["OPEN", "ORDERED", "REVOKED", "EXPIRED"]
    restaurant_id: str
    restaurant_name: str
    restaurant_city: str
    restaurant_is_open: bool
    restaurant_image_url: str | None = None
    owner_name: str
    share_token: str | None = None
    share_path: str | None = None
    expires_at: datetime
    revoked_at: datetime | None = None
    is_owner: bool
    is_member: bool
    can_checkout: bool
    member_count: int
    item_count: int
    subtotal_paise: int
    total_paise: int
    members: list[GroupOrderMemberOut] = Field(default_factory=list)
    contributions: list[GroupOrderContributionOut] = Field(default_factory=list)
    menu: list[GroupOrderDishOut] = Field(default_factory=list)
