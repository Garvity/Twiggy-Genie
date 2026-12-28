"""Two-step confirmation tickets: deterministic cart hash, preview, and atomic consume."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.guardrails import (
    ErrorCode,
    check_quantity_limits,
    dish_safety_verdict,
    exceeds_default_budget,
    requires_high_value_ack,
    status_for_code,
)
from app.models import Dish, OrderConfirmation, Restaurant, User
from app.schemas.order import OrderPreviewOut
from app.services.cart_service import build_cart_out, get_active_cart
from app.services.facts import current_local_time, dish_to_facts, restaurant_to_facts, user_to_facts
from app.services.profile_service import (
    require_complete_profile,
    require_restaurant_in_user_city,
)


@dataclass(frozen=True, slots=True)
class ConsumedConfirmation:
    id: uuid.UUID
    cart_id: uuid.UUID
    cart_hash: str
    total_paise: int
    requires_ack: bool


def address_snapshot_for_user(user: User) -> dict[str, Any]:
    """Build the canonical address JSON snapshot bound into cart_hash and orders."""
    return {
        "address": user.address,
        "lat": user.lat,
        "lng": user.lng,
        "city": user.city,
    }


def compute_cart_hash(
    *,
    restaurant_id: str,
    items: list[tuple[str, int, int]],
    address_snapshot: dict[str, Any],
) -> str:
    """Compute SHA-256 over restaurant_id, sorted (dish_id, qty, unit_price_paise), and address."""
    canonical = {
        "restaurant_id": restaurant_id,
        "items": sorted((did, qty, price) for did, qty, price in items),
        "address": {
            "address": address_snapshot.get("address"),
            "lat": address_snapshot.get("lat"),
            "lng": address_snapshot.get("lng"),
            "city": address_snapshot.get("city"),
        },
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _raise_code(code: ErrorCode, message: str, details: dict[str, Any] | None = None) -> None:
    raise AppError(code.value, message, status_code=status_for_code(code), details=details)


async def create_order_preview(
    session: AsyncSession,
    user: User,
    *,
    now: datetime | None = None,
) -> OrderPreviewOut:
    """Validate active cart guardrails and issue a single-use expiring confirmation id."""
    require_complete_profile(user)
    cart = await get_active_cart(session, user)
    if cart is None or not cart.items:
        _raise_code(ErrorCode.CART_EMPTY, "Your cart is empty. Add a dish before previewing.")
        raise AssertionError("unreachable")

    restaurant = await session.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        _raise_code(ErrorCode.NOT_FOUND, f"Restaurant '{cart.restaurant_id}' was not found.")
        raise AssertionError("unreachable")

    require_restaurant_in_user_city(user, restaurant)

    dish_ids = [item.dish_id for item in cart.items]
    dishes = list((await session.scalars(select(Dish).where(Dish.id.in_(dish_ids)))).all())
    dishes_by_id = {d.id: d for d in dishes}

    user_facts = user_to_facts(user)
    rest_facts = restaurant_to_facts(restaurant)
    local_t = current_local_time() if settings.enforce_open_hours else None

    total_qty = 0
    hash_items: list[tuple[str, int, int]] = []
    for item in cart.items:
        dish = dishes_by_id.get(item.dish_id)
        if dish is None:
            _raise_code(
                ErrorCode.DISH_UNAVAILABLE,
                f"Dish '{item.dish_id}' is no longer available.",
            )
            raise AssertionError("unreachable")

        verdict = dish_safety_verdict(
            user_facts,
            dish_to_facts(dish),
            rest_facts,
            enforce_open_hours=settings.enforce_open_hours,
            local_time=local_t,
        )
        if not verdict.allowed and verdict.code is not None:
            _raise_code(verdict.code, verdict.reason, verdict.details)

        total_qty += item.qty
        qty_verdict = check_quantity_limits(
            line_qty=item.qty,
            cart_qty=total_qty,
            max_qty_per_line=settings.max_qty_per_line,
            max_qty_per_cart=settings.max_qty_per_cart,
        )
        if not qty_verdict.allowed and qty_verdict.code is not None:
            _raise_code(qty_verdict.code, qty_verdict.reason, qty_verdict.details)

        hash_items.append((dish.id, item.qty, dish.price_paise))

    cart_out = build_cart_out(cart, restaurant, dishes_by_id, user)
    addr_snapshot = address_snapshot_for_user(user)
    cart_hash = compute_cart_hash(
        restaurant_id=restaurant.id,
        items=hash_items,
        address_snapshot=addr_snapshot,
    )

    current_time = now or datetime.now(tz=UTC)
    expires_at = current_time + timedelta(seconds=settings.confirm_ttl_seconds)
    needs_ack = requires_high_value_ack(cart_out.total_paise, settings.high_value_paise)
    over_budget = exceeds_default_budget(cart_out.total_paise, user.default_budget_paise)

    confirmation = OrderConfirmation(
        id=uuid.uuid4(),
        user_id=user.id,
        cart_id=cart.id,
        cart_hash=cart_hash,
        total_paise=cart_out.total_paise,
        requires_ack=needs_ack,
        expires_at=expires_at,
        consumed_at=None,
    )
    session.add(confirmation)
    await session.commit()
    await session.refresh(confirmation)

    return OrderPreviewOut(
        confirmation_id=confirmation.id,
        cart_id=cart.id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=cart_out.items,
        subtotal_paise=cart_out.subtotal_paise,
        delivery_fee_paise=cart_out.delivery_fee_paise,
        discount_paise=cart_out.discount_paise,
        total_paise=cart_out.total_paise,
        eta_minutes=cart_out.eta_minutes or settings.eta_handling_buffer_minutes,
        address_snapshot=addr_snapshot,
        requires_ack=needs_ack,
        exceeds_budget=over_budget,
        warnings=cart_out.warnings,
        expires_at=confirmation.expires_at,
    )


async def consume_confirmation_atomic(
    session: AsyncSession,
    *,
    confirmation_id: uuid.UUID,
    user_id: uuid.UUID,
    now: datetime | None = None,
) -> ConsumedConfirmation:
    """Atomically mark a confirmation consumed inside the caller's transaction."""
    current_time = now or datetime.now(tz=UTC)

    stmt = (
        update(OrderConfirmation)
        .where(
            OrderConfirmation.id == confirmation_id,
            OrderConfirmation.user_id == user_id,
            OrderConfirmation.consumed_at.is_(None),
            OrderConfirmation.expires_at > current_time,
        )
        .values(consumed_at=current_time)
        .returning(
            OrderConfirmation.id,
            OrderConfirmation.cart_id,
            OrderConfirmation.cart_hash,
            OrderConfirmation.total_paise,
            OrderConfirmation.requires_ack,
        )
    )
    row = (await session.execute(stmt)).first()
    if row is not None:
        return ConsumedConfirmation(
            id=row.id,
            cart_id=row.cart_id,
            cart_hash=row.cart_hash,
            total_paise=row.total_paise,
            requires_ack=bool(row.requires_ack),
        )

    # Explain failure only when the ticket belongs to this user (never leak existence across users).
    existing = (
        await session.scalars(
            select(OrderConfirmation).where(
                OrderConfirmation.id == confirmation_id,
                OrderConfirmation.user_id == user_id,
            )
        )
    ).first()
    if existing is None:
        _raise_code(
            ErrorCode.CONFIRMATION_INVALID,
            "Invalid confirmation id. Call preview_order first.",
        )
    elif existing.consumed_at is not None:
        _raise_code(
            ErrorCode.CONFIRMATION_USED,
            "This confirmation id has already been used.",
        )
    else:
        _raise_code(
            ErrorCode.CONFIRMATION_EXPIRED,
            "This confirmation id has expired. Call preview_order again.",
        )
    raise AssertionError("unreachable")
