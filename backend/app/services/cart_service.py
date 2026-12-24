"""Per-user cart service enforcing all safety, availability, mismatch, and qty guardrails."""

from __future__ import annotations

from sqlalchemy import select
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
from app.models import Cart, CartItem, CartStatus, Dish, Restaurant, User
from app.schemas.cart import CartLineOut, CartOut
from app.services.facts import current_local_time, dish_to_facts, restaurant_to_facts, user_to_facts
from app.services.geo import estimate_eta_minutes


def _raise_verdict(code: ErrorCode, reason: str, details: dict) -> None:
    raise AppError(code.value, reason, status_code=status_for_code(code), details=details)


def build_cart_out(
    cart: Cart | None,
    restaurant: Restaurant | None,
    dishes_by_id: dict[str, Dish],
    user: User,
) -> CartOut:
    """Build a CartOut snapshot with totals, ETA, budget/high-value flags, and safety warnings."""
    if cart is None or restaurant is None or not cart.items:
        return CartOut()

    user_facts = user_to_facts(user)
    rest_facts = restaurant_to_facts(restaurant)
    local_t = current_local_time() if settings.enforce_open_hours else None

    lines: list[CartLineOut] = []
    warnings: list[str] = []
    subtotal_paise = 0
    item_count = 0
    max_prep = 0

    for item in sorted(cart.items, key=lambda i: i.dish_id):
        dish = dishes_by_id.get(item.dish_id)
        if dish is None:
            warnings.append(f"Dish {item.dish_id} is no longer in the catalog.")
            continue

        verdict = dish_safety_verdict(
            user_facts,
            dish_to_facts(dish),
            rest_facts,
            enforce_open_hours=settings.enforce_open_hours,
            local_time=local_t,
        )
        if not verdict.allowed and verdict.reason:
            warnings.append(verdict.reason)

        line_total = dish.price_paise * item.qty
        subtotal_paise += line_total
        item_count += item.qty
        max_prep = max(max_prep, dish.prep_minutes)

        lines.append(
            CartLineOut(
                dish_id=dish.id,
                name=dish.name,
                diet_class=dish.diet_class,
                jain_friendly=dish.jain_friendly,
                allergens=list(dish.allergens or []),
                unit_price_paise=dish.price_paise,
                qty=item.qty,
                line_total_paise=line_total,
                prep_minutes=dish.prep_minutes,
                available=dish.available,
                image_url=dish.image_url,
            )
        )

    total_paise = subtotal_paise
    eta_minutes: int | None = None
    if max_prep > 0:
        eta_minutes, _dist = estimate_eta_minutes(
            prep_minutes=max_prep,
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
            user_lat=user.lat,
            user_lng=user.lng,
            travel_base_min=settings.travel_base_min,
            travel_min_per_km=settings.travel_min_per_km,
            fallback_city=user.city or restaurant.city,
        )

    over_budget = exceeds_default_budget(total_paise, user.default_budget_paise)
    if over_budget:
        warnings.append(
            f"Cart total (₹{total_paise // 100}) exceeds your default budget "
            f"(₹{user.default_budget_paise // 100})."
        )

    high_value = requires_high_value_ack(total_paise, settings.high_value_paise)
    if high_value:
        warnings.append(
            f"Order exceeds ₹{settings.high_value_paise // 100:,}. "
            "Explicit high-value acknowledgement is required before placing."
        )

    # Deduplicate warnings while preserving order.
    deduped_warnings = list(dict.fromkeys(warnings))

    return CartOut(
        cart_id=cart.id,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        restaurant_is_open=restaurant.is_open,
        items=lines,
        item_count=item_count,
        subtotal_paise=subtotal_paise,
        delivery_fee_paise=0,
        discount_paise=0,
        total_paise=total_paise,
        eta_minutes=eta_minutes,
        exceeds_budget=over_budget,
        requires_high_value_ack=high_value,
        warnings=deduped_warnings,
    )


async def get_active_cart(session: AsyncSession, user: User) -> Cart | None:
    """Fetch the user's single ACTIVE cart, if any."""
    return (
        await session.scalars(
            select(Cart).where(
                Cart.user_id == user.id,
                Cart.status == CartStatus.ACTIVE.value,
            )
        )
    ).first()


async def _load_cart_view(session: AsyncSession, user: User, cart: Cart | None) -> CartOut:
    if cart is None or not cart.items:
        return CartOut()
    restaurant = await session.get(Restaurant, cart.restaurant_id)
    dish_ids = [item.dish_id for item in cart.items]
    dishes = list((await session.scalars(select(Dish).where(Dish.id.in_(dish_ids)))).all())
    return build_cart_out(cart, restaurant, {d.id: d for d in dishes}, user)


async def view_cart(session: AsyncSession, user: User) -> CartOut:
    """Return the authenticated user's active cart with fresh totals and safety warnings."""
    cart = await get_active_cart(session, user)
    return await _load_cart_view(session, user, cart)


async def add_or_set_cart_item(
    session: AsyncSession,
    user: User,
    *,
    dish_id: str,
    qty: int,
    mode: str = "add",
    replace_cart: bool = False,
) -> CartOut:
    """Validate guardrails and add/set a dish in the authenticated user's active cart."""
    normalized_id = dish_id.strip().upper()
    dish = await session.get(Dish, normalized_id)
    if dish is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            f"Dish '{dish_id}' was not found.",
            status_code=status_for_code(ErrorCode.NOT_FOUND),
        )

    restaurant = await session.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            f"Restaurant '{dish.restaurant_id}' was not found.",
            status_code=status_for_code(ErrorCode.NOT_FOUND),
        )

    local_t = current_local_time() if settings.enforce_open_hours else None
    verdict = dish_safety_verdict(
        user_to_facts(user),
        dish_to_facts(dish),
        restaurant_to_facts(restaurant),
        enforce_open_hours=settings.enforce_open_hours,
        local_time=local_t,
    )
    if not verdict.allowed and verdict.code is not None:
        _raise_verdict(verdict.code, verdict.reason, verdict.details)

    if mode not in ("add", "set"):
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "mode must be 'add' or 'set'.",
            status_code=status_for_code(ErrorCode.VALIDATION_ERROR),
        )

    cart = await get_active_cart(session, user)
    if cart is not None and cart.restaurant_id != restaurant.id:
        if not replace_cart:
            raise AppError(
                ErrorCode.CART_RESTAURANT_MISMATCH,
                (
                    f"Your active cart is from {cart.restaurant_id}. "
                    "Clear it or pass replace_cart=true to switch restaurants."
                ),
                status_code=status_for_code(ErrorCode.CART_RESTAURANT_MISMATCH),
                details={
                    "active_restaurant_id": cart.restaurant_id,
                    "requested_restaurant_id": restaurant.id,
                },
            )
        cart.status = CartStatus.ABANDONED.value
        await session.flush()
        cart = None

    if cart is None:
        cart = Cart(
            user_id=user.id,
            restaurant_id=restaurant.id,
            status=CartStatus.ACTIVE.value,
            items=[],
        )
        session.add(cart)
        await session.flush()

    existing_item = next((i for i in cart.items if i.dish_id == dish.id), None)
    existing_qty = existing_item.qty if existing_item is not None else 0
    new_line_qty = existing_qty + qty if mode == "add" else qty
    other_qty = sum(i.qty for i in cart.items if i.dish_id != dish.id)
    new_cart_qty = other_qty + new_line_qty

    qty_verdict = check_quantity_limits(
        line_qty=new_line_qty,
        cart_qty=new_cart_qty,
        max_qty_per_line=settings.max_qty_per_line,
        max_qty_per_cart=settings.max_qty_per_cart,
    )
    if not qty_verdict.allowed and qty_verdict.code is not None:
        _raise_verdict(qty_verdict.code, qty_verdict.reason, qty_verdict.details)

    if existing_item is None:
        new_item = CartItem(cart_id=cart.id, dish_id=dish.id, qty=new_line_qty)
        cart.items.append(new_item)
        session.add(new_item)
    else:
        existing_item.qty = new_line_qty

    await session.commit()
    await session.refresh(cart, attribute_names=["items"])
    return await _load_cart_view(session, user, cart)


async def remove_cart_item(
    session: AsyncSession,
    user: User,
    dish_id: str,
) -> CartOut:
    """Remove a single dish from the user's active cart; abandon cart if empty."""
    normalized_id = dish_id.strip().upper()
    cart = await get_active_cart(session, user)
    if cart is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            "No active cart found.",
            status_code=status_for_code(ErrorCode.NOT_FOUND),
        )

    target = next((i for i in cart.items if i.dish_id == normalized_id), None)
    if target is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            f"Dish '{dish_id}' is not in your cart.",
            status_code=status_for_code(ErrorCode.NOT_FOUND),
        )

    cart.items.remove(target)
    await session.delete(target)
    if not cart.items:
        cart.status = CartStatus.ABANDONED.value

    await session.commit()
    if cart.status != CartStatus.ACTIVE.value:
        return CartOut()
    await session.refresh(cart, attribute_names=["items"])
    return await _load_cart_view(session, user, cart)


async def clear_cart(session: AsyncSession, user: User) -> CartOut:
    """Mark the user's active cart as ABANDONED (idempotent when already empty)."""
    cart = await get_active_cart(session, user)
    if cart is not None:
        cart.status = CartStatus.ABANDONED.value
        await session.commit()
    return CartOut()
