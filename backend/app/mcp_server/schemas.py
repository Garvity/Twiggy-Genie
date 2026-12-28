"""Typed MCP tool output models in rupees (*_inr) and mappers from REST schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.cart import CartLineOut, CartOut
from app.schemas.common import paise_to_rupees
from app.schemas.menu import MenuOut
from app.schemas.order import CancelOrderOut, OrderOut, OrderPreviewOut
from app.schemas.restaurant import (
    DishOut,
    RestaurantSearchResponse,
    RestaurantSummary,
)


class MCPDish(BaseModel):
    id: str
    restaurant_id: str
    name: str
    base_name: str
    variant: str | None = None
    diet_class: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price_inr: float
    prep_minutes: int
    rating: float
    available: bool
    image_url: str | None = None


class MCPRestaurant(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: float | None = None
    road_distance_km: float | None = None
    eta_minutes: int | None = None
    image_url: str | None = None


class MCPSearchResult(BaseModel):
    restaurant: MCPRestaurant
    matching_dishes: list[MCPDish] = Field(default_factory=list)
    hidden_for_safety: int = 0
    matching_dishes_total: int = 0


class MCPSearchResponse(BaseModel):
    city: str | None = None
    total: int
    results: list[MCPSearchResult]
    offset: int = 0
    limit: int = 20
    has_more: bool = False
    next_offset: int | None = None


class MCPMenuResponse(BaseModel):
    restaurant: MCPRestaurant
    dishes: list[MCPDish]
    hidden_for_safety: int = 0
    total_dishes: int = 0
    offset: int = 0
    limit: int | None = None
    has_more: bool = False
    next_offset: int | None = None


class MCPCartLine(BaseModel):
    dish_id: str
    name: str
    diet_class: str
    jain_friendly: bool
    allergens: list[str]
    unit_price_inr: float
    qty: int
    line_total_inr: float
    prep_minutes: int
    available: bool


class MCPCartResponse(BaseModel):
    cart_id: str | None = None
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    restaurant_is_open: bool | None = None
    items: list[MCPCartLine] = Field(default_factory=list)
    item_count: int = 0
    subtotal_inr: float = 0.0
    delivery_fee_inr: float = 0.0
    discount_inr: float = 0.0
    total_inr: float = 0.0
    eta_minutes: int | None = None
    exceeds_budget: bool = False
    requires_high_value_ack: bool = False
    warnings: list[str] = Field(default_factory=list)
    reset_reason: str | None = None
    existing_items_note: str | None = None


class MCPOrderPreviewResponse(BaseModel):
    confirmation_id: str
    cart_id: str
    restaurant_id: str
    restaurant_name: str
    items: list[MCPCartLine]
    subtotal_inr: float
    delivery_fee_inr: float = 0.0
    discount_inr: float = 0.0
    total_inr: float
    eta_minutes: int
    address_snapshot: dict[str, Any]
    requires_ack: bool
    exceeds_budget: bool
    warnings: list[str] = Field(default_factory=list)
    expires_at: datetime


class MCPOrderItem(BaseModel):
    dish_id: str
    name: str
    unit_price_inr: float
    qty: int
    line_total_inr: float


class MCPOrderEvent(BaseModel):
    status: str
    at: datetime


class MCPOrderResponse(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: str | None = None
    confirmation_id: str
    status: str
    subtotal_inr: float
    delivery_fee_inr: float
    discount_inr: float
    total_inr: float
    eta_minutes: int
    address_snapshot: dict[str, Any]
    placed_at: datetime
    cancelled_at: datetime | None = None
    items: list[MCPOrderItem] = Field(default_factory=list)
    events: list[MCPOrderEvent] = Field(default_factory=list)


class MCPCancelOrderResponse(BaseModel):
    id: str
    status: str
    cancelled_at: datetime
    message: str


def map_dish(dish: DishOut) -> MCPDish:
    return MCPDish(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        base_name=dish.base_name,
        variant=dish.variant,
        diet_class=dish.diet_class,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens,
        price_inr=paise_to_rupees(dish.price_paise),
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        available=dish.available,
        image_url=dish.image_url,
    )


def map_restaurant(r: RestaurantSummary) -> MCPRestaurant:
    return MCPRestaurant(
        id=r.id,
        name=r.name,
        city=r.city,
        cuisine=r.cuisine,
        rating=r.rating,
        open_hours=r.open_hours,
        is_open=r.is_open,
        price_band=r.price_band,
        distance_km=r.distance_km,
        road_distance_km=r.road_distance_km,
        eta_minutes=r.eta_minutes,
        image_url=r.image_url,
    )


def map_search(resp: RestaurantSearchResponse) -> MCPSearchResponse:
    return MCPSearchResponse(
        city=resp.city,
        total=resp.total,
        results=[
            MCPSearchResult(
                restaurant=map_restaurant(item.restaurant),
                matching_dishes=[map_dish(d) for d in item.matching_dishes],
                hidden_for_safety=item.hidden_for_safety,
                matching_dishes_total=item.matching_dishes_total,
            )
            for item in resp.results
        ],
        offset=resp.offset,
        limit=resp.limit,
        has_more=resp.has_more,
        next_offset=resp.next_offset,
    )


def map_menu(menu: MenuOut) -> MCPMenuResponse:
    return MCPMenuResponse(
        restaurant=map_restaurant(menu.restaurant),
        dishes=[map_dish(d) for d in menu.dishes],
        hidden_for_safety=menu.hidden_for_safety,
        total_dishes=menu.total_dishes,
        offset=menu.offset,
        limit=menu.limit,
        has_more=menu.has_more,
        next_offset=menu.next_offset,
    )


def map_cart_line(line: CartLineOut) -> MCPCartLine:
    return MCPCartLine(
        dish_id=line.dish_id,
        name=line.name,
        diet_class=line.diet_class,
        jain_friendly=line.jain_friendly,
        allergens=line.allergens,
        unit_price_inr=paise_to_rupees(line.unit_price_paise),
        qty=line.qty,
        line_total_inr=paise_to_rupees(line.line_total_paise),
        prep_minutes=line.prep_minutes,
        available=line.available,
    )


def map_cart(cart: CartOut) -> MCPCartResponse:
    return MCPCartResponse(
        cart_id=str(cart.cart_id) if cart.cart_id else None,
        restaurant_id=cart.restaurant_id,
        restaurant_name=cart.restaurant_name,
        restaurant_is_open=cart.restaurant_is_open,
        items=[map_cart_line(item) for item in cart.items],
        item_count=cart.item_count,
        subtotal_inr=paise_to_rupees(cart.subtotal_paise),
        delivery_fee_inr=paise_to_rupees(cart.delivery_fee_paise),
        discount_inr=paise_to_rupees(cart.discount_paise),
        total_inr=paise_to_rupees(cart.total_paise),
        eta_minutes=cart.eta_minutes,
        exceeds_budget=cart.exceeds_budget,
        requires_high_value_ack=cart.requires_high_value_ack,
        warnings=cart.warnings,
        reset_reason=cart.reset_reason,
        existing_items_note=cart.existing_items_note,
    )


def map_preview(preview: OrderPreviewOut) -> MCPOrderPreviewResponse:
    return MCPOrderPreviewResponse(
        confirmation_id=str(preview.confirmation_id),
        cart_id=str(preview.cart_id),
        restaurant_id=preview.restaurant_id,
        restaurant_name=preview.restaurant_name,
        items=[map_cart_line(item) for item in preview.items],
        subtotal_inr=paise_to_rupees(preview.subtotal_paise),
        delivery_fee_inr=paise_to_rupees(preview.delivery_fee_paise),
        discount_inr=paise_to_rupees(preview.discount_paise),
        total_inr=paise_to_rupees(preview.total_paise),
        eta_minutes=preview.eta_minutes,
        address_snapshot=preview.address_snapshot,
        requires_ack=preview.requires_ack,
        exceeds_budget=preview.exceeds_budget,
        warnings=preview.warnings,
        expires_at=preview.expires_at,
    )


def map_order(order: OrderOut) -> MCPOrderResponse:
    return MCPOrderResponse(
        id=str(order.id),
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant_name,
        confirmation_id=str(order.confirmation_id),
        status=order.status,
        subtotal_inr=paise_to_rupees(order.subtotal_paise),
        delivery_fee_inr=paise_to_rupees(order.delivery_fee_paise),
        discount_inr=paise_to_rupees(order.discount_paise),
        total_inr=paise_to_rupees(order.total_paise),
        eta_minutes=order.eta_minutes,
        address_snapshot=order.address_snapshot,
        placed_at=order.placed_at,
        cancelled_at=order.cancelled_at,
        items=[
            MCPOrderItem(
                dish_id=item.dish_id,
                name=item.name,
                unit_price_inr=paise_to_rupees(item.unit_price_paise),
                qty=item.qty,
                line_total_inr=paise_to_rupees(item.line_total_paise),
            )
            for item in order.items
        ],
        events=[MCPOrderEvent(status=ev.status, at=ev.at) for ev in order.events],
    )


def map_cancel(cancel: CancelOrderOut) -> MCPCancelOrderResponse:
    return MCPCancelOrderResponse(
        id=str(cancel.id),
        status=cancel.status,
        cancelled_at=cancel.cancelled_at,
        message=cancel.message,
    )
