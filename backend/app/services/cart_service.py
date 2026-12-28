"""Per-user cart service enforcing safety, availability, mismatch, staleness, and qty rules."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.core.redis import cache_delete, cache_get_json, cache_set_json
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
from app.services.mapping_service import road_distance_between_user_and
from app.services.profile_service import (
    require_complete_profile,
    require_restaurant_in_user_city,
)

STALE_CART_WARNING = "Your earlier cart had expired."


def _raise_verdict(code: ErrorCode, reason: str, details: dict) -> None:
    raise AppError(code.value, reason, status_code=status_for_code(code), details=details)


def _ensure_aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def is_cart_stale(
    cart: Cart,
    *,
    now: datetime | None = None,
    stale_hours: int | None = None,
) -> bool:
    """Return True when an ACTIVE cart has been untouched past CART_STALE_HOURS."""
    updated_at = getattr(cart, "updated_at", None)
    if updated_at is None:
        return False
    hours = settings.cart_stale_hours if stale_hours is None else stale_hours
    current = _ensure_aware(now or datetime.now(tz=UTC))
    return (current - _ensure_aware(updated_at)) > timedelta(hours=hours)


def build_cart_out(
    cart: Cart | None,
    restaurant: Restaurant | None,
    dishes_by_id: dict[str, Dish],
    user: User,
    *,
    reset_reason: str | None = None,
    extra_warnings: list[str] | None = None,
    existing_items_note: str | None = None,
    origin_thread_id: str | None = None,
    road_distance_km: float | None = None,
) -> CartOut:
    """Build a CartOut snapshot with totals, ETA, budget/high-value flags, and safety warnings."""
    if cart is None or restaurant is None or not cart.items:
        return CartOut(
            warnings=list(extra_warnings or []),
            reset_reason=reset_reason,
            existing_items_note=existing_items_note,
        )

    user_facts = user_to_facts(user)
    rest_facts = restaurant_to_facts(restaurant)
    local_t = current_local_time() if settings.enforce_open_hours else None

    lines: list[CartLineOut] = []
    warnings: list[str] = list(extra_warnings or [])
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
            road_distance_km=road_distance_km,
        )

    over_budget = exceeds_default_budget(total_paise, user.default_budget_paise)
    if over_budget:
        warnings.append(
            f"Cart total (₹{total_paise // 100}) exceeds your default budget "
            f"(₹{user.default_budget_paise // 100})."
        )

    high_value = requires_high_value_ack(total_paise, settings.high_value_paise)
    if high_value:
        total_txt = (
            f"₹{total_paise // 100:,}"
            if total_paise % 100 == 0
            else f"₹{total_paise / 100:,.2f}"
        )
        threshold_txt = f"₹{settings.high_value_paise // 100:,}"
        warnings.append(
            f"Your order total is {total_txt}, which exceeds the {threshold_txt} "
            "confirmation threshold. Please review the order preview and explicitly "
            "confirm before placing your order."
        )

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
        reset_reason=reset_reason,
        existing_items_note=existing_items_note,
        origin_thread_id=origin_thread_id,
    )


async def get_active_cart(session: AsyncSession, user: User) -> Cart | None:
    """Fetch the user's single ACTIVE cart, if any (never mutates updated_at)."""
    return (
        await session.scalars(
            select(Cart).where(
                Cart.user_id == user.id,
                Cart.status == CartStatus.ACTIVE.value,
            )
        )
    ).first()


def _cart_origin_key(user_id: object, cart_id: object) -> str:
    return f"twiggy:cart_origin:{user_id}:{cart_id}"


async def _get_cart_origin(user_id: object, cart_id: object) -> str | None:
    cached = await cache_get_json(_cart_origin_key(user_id, cart_id))
    if isinstance(cached, dict):
        tid = cached.get("thread_id")
        if isinstance(tid, str):
            return tid
    return None


async def _set_cart_origin(user_id: object, cart_id: object, thread_id: str) -> None:
    ttl_seconds = max(3600, int(settings.cart_stale_hours) * 3600)
    await cache_set_json(
        _cart_origin_key(user_id, cart_id),
        {"thread_id": thread_id},
        ttl_seconds=ttl_seconds,
    )


async def _load_cart_view(
    session: AsyncSession,
    user: User,
    cart: Cart | None,
    *,
    reset_reason: str | None = None,
    extra_warnings: list[str] | None = None,
    existing_items_note: str | None = None,
    known_restaurant: Restaurant | None = None,
    known_dishes: dict[str, Dish] | None = None,
    origin_thread_id: str | None = None,
    origin_loaded: bool = False,
) -> CartOut:
    if cart is None or not cart.items:
        return CartOut(
            warnings=list(extra_warnings or []),
            reset_reason=reset_reason,
            existing_items_note=existing_items_note,
        )
    dish_ids = [item.dish_id for item in cart.items]
    dishes_by_id: dict[str, Dish] = dict(known_dishes or {})
    missing_dish_ids = [did for did in dish_ids if did not in dishes_by_id]
    restaurant = known_restaurant

    if restaurant is None and missing_dish_ids:
        rows = (
            await session.execute(
                select(Dish, Restaurant)
                .join(Restaurant, Dish.restaurant_id == Restaurant.id)
                .where(Dish.id.in_(missing_dish_ids))
            )
        ).all()
        for d, r in rows:
            dishes_by_id[d.id] = d
            if r.id == cart.restaurant_id:
                restaurant = r
        if restaurant is None:
            restaurant = await session.get(Restaurant, cart.restaurant_id)
    else:
        if restaurant is None:
            restaurant = await session.get(Restaurant, cart.restaurant_id)
        if missing_dish_ids:
            fetched = list(
                (await session.scalars(select(Dish).where(Dish.id.in_(missing_dish_ids)))).all()
            )
            for d in fetched:
                dishes_by_id[d.id] = d

    resolved_origin = (
        origin_thread_id if origin_loaded else await _get_cart_origin(user.id, cart.id)
    )
    routed_km: float | None = None
    if restaurant is not None:
        routed_km = await road_distance_between_user_and(
            user_lat=user.lat,
            user_lng=user.lng,
            user_city=user.city,
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
        )
    return build_cart_out(
        cart,
        restaurant,
        dishes_by_id,
        user,
        reset_reason=reset_reason,
        extra_warnings=extra_warnings,
        existing_items_note=existing_items_note,
        origin_thread_id=resolved_origin,
        road_distance_km=routed_km,
    )


async def view_cart(
    session: AsyncSession,
    user: User,
    *,
    now: datetime | None = None,
) -> CartOut:
    """Return the authenticated user's active cart; expire stale carts lazily.

    Never touches `updated_at` on a fresh cart. Locks the cart row before
    marking it ABANDONED so a concurrent update cannot be silently lost.
    """
    cart = await get_active_cart(session, user)
    if cart is not None and is_cart_stale(cart, now=now):
        locked = (
            await session.scalars(
                select(Cart)
                .where(
                    Cart.id == cart.id,
                    Cart.status == CartStatus.ACTIVE.value,
                )
                .with_for_update()
            )
        ).first()
        if locked is not None and is_cart_stale(locked, now=now):
            locked.status = CartStatus.ABANDONED.value
            locked.cart_reset_reason = "STALE"
            from app.models import GroupOrderStatus
            from app.services.group_order_service import sync_owner_cart_mutation

            await sync_owner_cart_mutation(
                session, locked, user.id, close_status=GroupOrderStatus.EXPIRED, now=now
            )
            await session.commit()
            return CartOut(
                reset_reason="STALE",
                warnings=[STALE_CART_WARNING],
            )
        cart = locked
    return await _load_cart_view(session, user, cart)


async def _load_dishes_by_id(
    session: AsyncSession,
    existing_items: list[CartItem],
    known_dishes: dict[str, Dish],
) -> dict[str, Dish]:
    missing_ids = [i.dish_id for i in existing_items if i.dish_id not in known_dishes]
    if not missing_ids:
        return known_dishes
    rows = list((await session.scalars(select(Dish).where(Dish.id.in_(missing_ids)))).all())
    merged = dict(known_dishes)
    for row in rows:
        merged[row.id] = row
    return merged


def _format_existing_items_note(
    existing_items: list[CartItem],
    dishes_by_id: dict[str, Dish],
) -> str | None:
    if not existing_items:
        return None
    parts = [
        f"{i.qty} x {dishes_by_id[i.dish_id].name if i.dish_id in dishes_by_id else i.dish_id}"
        for i in existing_items
    ]
    return f"Already in your cart: {', '.join(parts)}."


async def add_or_set_cart_item(
    session: AsyncSession,
    user: User,
    *,
    dish_id: str,
    qty: int,
    mode: str = "add",
    replace_cart: bool = False,
    thread_id: str | None = None,
    now: datetime | None = None,
) -> CartOut:
    """Validate guardrails and add/set a dish in the authenticated user's active cart.

    Supports `mode="set", qty=0` to remove a line, lazy stale-cart expiration,
    explicit restaurant replacement (`cart_reset_reason="REPLACED"`), and
    safe retry on concurrent first-add unique constraint races.
    """
    normalized_id = dish_id.strip().upper()
    if mode == "set" and qty == 0:
        return await remove_cart_item(session, user, normalized_id, now=now)

    require_complete_profile(user)

    row = (
        await session.execute(
            select(Dish, Restaurant)
            .join(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(Dish.id == normalized_id)
        )
    ).first()
    if row is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            f"Dish '{dish_id}' was not found.",
            status_code=status_for_code(ErrorCode.NOT_FOUND),
        )
    dish, restaurant = row
    known_dishes: dict[str, Dish] = {dish.id: dish}

    require_restaurant_in_user_city(user, restaurant)

    if mode not in ("add", "set"):
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "mode must be 'add' or 'set'.",
            status_code=status_for_code(ErrorCode.VALIDATION_ERROR),
        )

    if qty < 1:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "qty must be >= 1 when adding items.",
            status_code=status_for_code(ErrorCode.VALIDATION_ERROR),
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

    current_time = _ensure_aware(now or datetime.now(tz=UTC))
    reset_reason: str | None = None
    extra_warnings: list[str] = []
    existing_items_note: str | None = None

    cart = await get_active_cart(session, user)
    if cart is not None and is_cart_stale(cart, now=current_time):
        cart.status = CartStatus.ABANDONED.value
        cart.cart_reset_reason = "STALE"
        from app.models import GroupOrderStatus
        from app.services.group_order_service import sync_owner_cart_mutation

        await sync_owner_cart_mutation(
            session, cart, user.id, close_status=GroupOrderStatus.EXPIRED, now=current_time
        )
        await session.flush()
        cart = None
        reset_reason = "STALE"
        extra_warnings.append(STALE_CART_WARNING)

    if cart is not None and cart.restaurant_id != restaurant.id:
        active_rest = await session.get(Restaurant, cart.restaurant_id)
        active_rest_name = active_rest.name if active_rest is not None else cart.restaurant_id
        if not replace_cart:
            raise AppError(
                ErrorCode.CART_RESTAURANT_MISMATCH,
                (
                    f"Your active cart already has items from {active_rest_name}. "
                    "Would you like to replace it and start a new cart from "
                    f"{restaurant.name}?"
                ),
                status_code=status_for_code(ErrorCode.CART_RESTAURANT_MISMATCH),
                details={
                    "active_restaurant_id": cart.restaurant_id,
                    "active_restaurant_name": active_rest_name,
                    "requested_restaurant_id": restaurant.id,
                    "requested_restaurant_name": restaurant.name,
                    "requested_dish_id": dish.id,
                    "requested_dish_name": dish.name,
                },
            )
        cart.status = CartStatus.ABANDONED.value
        cart.cart_reset_reason = "REPLACED"
        from app.models import GroupOrderStatus
        from app.services.group_order_service import sync_owner_cart_mutation

        await sync_owner_cart_mutation(
            session, cart, user.id, close_status=GroupOrderStatus.REVOKED, now=current_time
        )
        await session.flush()
        await cache_delete(_cart_origin_key(user.id, cart.id))
        cart = None
        reset_reason = "REPLACED"
    elif cart is not None and replace_cart:
        # Honor explicit replacement even for same-restaurant adds (e.g. from a new chat).
        cart.status = CartStatus.ABANDONED.value
        cart.cart_reset_reason = "REPLACED"
        from app.models import GroupOrderStatus
        from app.services.group_order_service import sync_owner_cart_mutation

        await sync_owner_cart_mutation(
            session, cart, user.id, close_status=GroupOrderStatus.REVOKED, now=current_time
        )
        await session.flush()
        await cache_delete(_cart_origin_key(user.id, cart.id))
        cart = None
        reset_reason = "REPLACED"

    if cart is None:
        new_cart = Cart(
            user_id=user.id,
            restaurant_id=restaurant.id,
            status=CartStatus.ACTIVE.value,
            items=[],
        )
        try:
            async with session.begin_nested():
                session.add(new_cart)
                await session.flush()
            cart = new_cart
        except IntegrityError:
            # Another concurrent first add won the partial unique index race; reuse it.
            cart = await get_active_cart(session, user)
            if cart is None:
                raise
            if cart.restaurant_id != restaurant.id:
                active_rest = await session.get(Restaurant, cart.restaurant_id)
                active_rest_name = (
                    active_rest.name if active_rest is not None else cart.restaurant_id
                )
                if not replace_cart:
                    raise AppError(
                        ErrorCode.CART_RESTAURANT_MISMATCH,
                        (
                            f"Your active cart already has items from {active_rest_name}. "
                            "Would you like to replace it and start a new cart from "
                            f"{restaurant.name}?"
                        ),
                        status_code=status_for_code(ErrorCode.CART_RESTAURANT_MISMATCH),
                        details={
                            "active_restaurant_id": cart.restaurant_id,
                            "active_restaurant_name": active_rest_name,
                            "requested_restaurant_id": restaurant.id,
                            "requested_restaurant_name": restaurant.name,
                            "requested_dish_id": dish.id,
                            "requested_dish_name": dish.name,
                        },
                    ) from None
                cart.status = CartStatus.ABANDONED.value
                cart.cart_reset_reason = "REPLACED"
                await session.flush()
                replacement = Cart(
                    user_id=user.id,
                    restaurant_id=restaurant.id,
                    status=CartStatus.ACTIVE.value,
                    items=[],
                )
                session.add(replacement)
                await session.flush()
                cart = replacement
                reset_reason = "REPLACED"

    if cart.items:
        # Load any other cart dishes once and reuse them for both note and response view.
        known_dishes = await _load_dishes_by_id(session, list(cart.items), known_dishes)
        existing_items_note = _format_existing_items_note(list(cart.items), known_dishes)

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

    from app.services.group_order_service import sync_owner_cart_mutation

    await sync_owner_cart_mutation(
        session,
        cart,
        user.id,
        dish_id=dish.id,
        new_total_qty=new_line_qty,
        now=current_time,
    )
    cart.updated_at = current_time
    await session.commit()

    origin_thread_id: str | None = None
    origin_loaded = False
    if thread_id and (reset_reason in ("REPLACED", "STALE") or len(cart.items) == 1):
        await _set_cart_origin(user.id, cart.id, thread_id)
        origin_thread_id = thread_id
        origin_loaded = True
    elif thread_id:
        origin_thread_id = await _get_cart_origin(user.id, cart.id)
        if origin_thread_id is None:
            await _set_cart_origin(user.id, cart.id, thread_id)
            origin_thread_id = thread_id
        origin_loaded = True

    return await _load_cart_view(
        session,
        user,
        cart,
        reset_reason=reset_reason,
        extra_warnings=extra_warnings,
        existing_items_note=existing_items_note,
        known_restaurant=restaurant,
        known_dishes=known_dishes,
        origin_thread_id=origin_thread_id,
        origin_loaded=origin_loaded,
    )


async def remove_cart_item(
    session: AsyncSession,
    user: User,
    dish_id: str,
    *,
    now: datetime | None = None,
) -> CartOut:
    """Remove a single dish from the user's active cart; expire stale carts or abandon if empty."""
    normalized_id = dish_id.strip().upper()
    cart = await get_active_cart(session, user)
    if cart is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            "No active cart found.",
            status_code=status_for_code(ErrorCode.NOT_FOUND),
        )

    if is_cart_stale(cart, now=now):
        cart.status = CartStatus.ABANDONED.value
        cart.cart_reset_reason = "STALE"
        await session.commit()
        return CartOut(
            reset_reason="STALE",
            warnings=[STALE_CART_WARNING],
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
    from app.models import GroupOrderStatus
    from app.services.group_order_service import sync_owner_cart_mutation

    if not cart.items:
        cart.status = CartStatus.ABANDONED.value
        cart.cart_reset_reason = "CLEARED"
        await sync_owner_cart_mutation(
            session, cart, user.id, close_status=GroupOrderStatus.REVOKED, now=now
        )
    else:
        await sync_owner_cart_mutation(
            session, cart, user.id, dish_id=normalized_id, new_total_qty=0, now=now
        )
        cart.updated_at = _ensure_aware(now or datetime.now(tz=UTC))

    await session.commit()
    if cart.status != CartStatus.ACTIVE.value:
        await cache_delete(_cart_origin_key(user.id, cart.id))
        return CartOut(reset_reason="CLEARED")
    return await _load_cart_view(session, user, cart)


async def clear_cart(session: AsyncSession, user: User) -> CartOut:
    """Mark the user's active cart as ABANDONED (idempotent when already empty)."""
    cart = await get_active_cart(session, user)
    if cart is not None:
        cart.status = CartStatus.ABANDONED.value
        cart.cart_reset_reason = "CLEARED"
        from app.models import GroupOrderStatus
        from app.services.group_order_service import sync_owner_cart_mutation

        await sync_owner_cart_mutation(
            session, cart, user.id, close_status=GroupOrderStatus.REVOKED
        )
        await session.commit()
        await cache_delete(_cart_origin_key(user.id, cart.id))
        return CartOut(reset_reason="CLEARED")
    return CartOut()
