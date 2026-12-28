"""Order placement (transactional re-checks), tracking, listing, and cancellation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.guardrails import (
    ErrorCode,
    check_high_value_ack,
    check_quantity_limits,
    dish_safety_verdict,
    status_for_code,
)
from app.models import (
    Cart,
    CartStatus,
    Dish,
    Order,
    OrderEvent,
    OrderItem,
    OrderStatus,
    Restaurant,
    User,
)
from app.schemas.order import CancelOrderOut, OrderEventOut, OrderItemOut, OrderOut
from app.services.confirmation_service import (
    address_snapshot_for_user,
    compute_cart_hash,
    consume_confirmation_atomic,
)
from app.services.facts import current_local_time, dish_to_facts, restaurant_to_facts, user_to_facts
from app.services.geo import estimate_eta_minutes
from app.services.mapping_service import road_distance_between_user_and
from app.services.profile_service import (
    require_complete_profile,
    require_restaurant_in_user_city,
)
from app.services.simulator import advance_order_if_needed, advance_orders_batch, can_cancel


def _raise_code(code: ErrorCode, message: str, details: dict | None = None) -> None:
    raise AppError(code.value, message, status_code=status_for_code(code), details=details)


def _to_order_out(order: Order, restaurant_name: str | None = None) -> OrderOut:
    return OrderOut(
        id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=restaurant_name,
        confirmation_id=order.confirmation_id,
        status=order.status,
        subtotal_paise=order.subtotal_paise,
        delivery_fee_paise=order.delivery_fee_paise,
        discount_paise=order.discount_paise,
        total_paise=order.total_paise,
        eta_minutes=order.eta_minutes,
        address_snapshot=order.address_snapshot,
        placed_at=order.placed_at,
        cancelled_at=order.cancelled_at,
        items=[
            OrderItemOut(
                dish_id=item.dish_id,
                name=item.name,
                unit_price_paise=item.unit_price_paise,
                qty=item.qty,
                line_total_paise=item.unit_price_paise * item.qty,
            )
            for item in order.items
        ],
        events=[OrderEventOut(status=ev.status, at=ev.at) for ev in order.events],
    )


async def place_order(
    session: AsyncSession,
    user: User,
    *,
    confirmation_id: uuid.UUID,
    ack_high_value: bool = False,
    idempotency_key: str | None = None,
    now: datetime | None = None,
) -> OrderOut:
    """Atomically consume confirmation, re-check every guardrail, and create the order."""
    require_complete_profile(user)
    if idempotency_key:
        existing_order = (
            await session.scalars(
                select(Order).where(
                    Order.user_id == user.id,
                    Order.idempotency_key == idempotency_key,
                )
            )
        ).first()
        if existing_order is not None:
            await advance_order_if_needed(session, existing_order, now=now)
            rest = await session.get(Restaurant, existing_order.restaurant_id)
            return _to_order_out(existing_order, rest.name if rest else None)

    current_time = now or datetime.now(tz=UTC)
    consumed = await consume_confirmation_atomic(
        session,
        confirmation_id=confirmation_id,
        user_id=user.id,
        now=current_time,
    )

    cart = (
        await session.scalars(
            select(Cart).where(
                Cart.id == consumed.cart_id,
                Cart.user_id == user.id,
                Cart.status == CartStatus.ACTIVE.value,
            )
        )
    ).first()
    if cart is None or not cart.items:
        await session.rollback()
        _raise_code(ErrorCode.CART_EMPTY, "Active cart no longer exists or is empty.")
        raise AssertionError("unreachable")

    restaurant = await session.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        await session.rollback()
        _raise_code(ErrorCode.NOT_FOUND, f"Restaurant '{cart.restaurant_id}' was not found.")
        raise AssertionError("unreachable")

    try:
        require_restaurant_in_user_city(user, restaurant)
    except AppError:
        await session.rollback()
        raise

    dish_ids = [item.dish_id for item in cart.items]
    dishes = list((await session.scalars(select(Dish).where(Dish.id.in_(dish_ids)))).all())
    dishes_by_id = {d.id: d for d in dishes}

    user_facts = user_to_facts(user)
    rest_facts = restaurant_to_facts(restaurant)
    local_t = current_local_time() if settings.enforce_open_hours else None

    hash_items: list[tuple[str, int, int]] = []
    order_items: list[OrderItem] = []
    subtotal_paise = 0
    max_prep = 0
    total_qty = 0

    for item in cart.items:
        dish = dishes_by_id.get(item.dish_id)
        if dish is None:
            await session.rollback()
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
            await session.rollback()
            _raise_code(verdict.code, verdict.reason, verdict.details)

        total_qty += item.qty
        qty_verdict = check_quantity_limits(
            line_qty=item.qty,
            cart_qty=total_qty,
            max_qty_per_line=settings.max_qty_per_line,
            max_qty_per_cart=settings.max_qty_per_cart,
        )
        if not qty_verdict.allowed and qty_verdict.code is not None:
            await session.rollback()
            _raise_code(qty_verdict.code, qty_verdict.reason, qty_verdict.details)

        hash_items.append((dish.id, item.qty, dish.price_paise))
        subtotal_paise += dish.price_paise * item.qty
        max_prep = max(max_prep, dish.prep_minutes)
        order_items.append(
            OrderItem(
                dish_id=dish.id,
                name=dish.name,
                unit_price_paise=dish.price_paise,
                qty=item.qty,
            )
        )

    addr_snapshot = address_snapshot_for_user(user)
    current_hash = compute_cart_hash(
        restaurant_id=restaurant.id,
        items=hash_items,
        address_snapshot=addr_snapshot,
    )
    if current_hash != consumed.cart_hash:
        await session.rollback()
        _raise_code(
            ErrorCode.CONFIRMATION_CART_CHANGED,
            "Cart or delivery address changed after preview. Call preview_order again.",
        )

    total_paise = subtotal_paise
    ack_verdict = check_high_value_ack(
        total_paise=total_paise,
        ack_high_value=ack_high_value,
        threshold_paise=settings.high_value_paise,
    )
    if not ack_verdict.allowed and ack_verdict.code is not None:
        await session.rollback()
        _raise_code(ack_verdict.code, ack_verdict.reason, ack_verdict.details)

    routed_km = await road_distance_between_user_and(
            user_lat=user.lat,
            user_lng=user.lng,
            user_city=user.city,
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
        )
    eta_minutes, _dist = estimate_eta_minutes(
        prep_minutes=max_prep,
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user.lat,
        user_lng=user.lng,
        travel_base_min=settings.travel_base_min,
        travel_min_per_km=settings.travel_min_per_km,
        fallback_city=user.city or restaurant.city,
        road_distance_km=routed_km,
    )

    order = Order(
        id=uuid.uuid4(),
        user_id=user.id,
        restaurant_id=restaurant.id,
        confirmation_id=consumed.id,
        status=OrderStatus.PLACED.value,
        subtotal_paise=subtotal_paise,
        delivery_fee_paise=0,
        discount_paise=0,
        total_paise=total_paise,
        address_snapshot=addr_snapshot,
        eta_minutes=eta_minutes,
        placed_at=current_time,
        idempotency_key=idempotency_key,
    )
    order.items = order_items
    order.events = [OrderEvent(status=OrderStatus.PLACED.value, at=current_time)]

    session.add(order)
    cart.status = CartStatus.ORDERED.value
    from app.models import GroupOrderStatus
    from app.services.group_order_service import sync_owner_cart_mutation

    await sync_owner_cart_mutation(
        session, cart, user.id, close_status=GroupOrderStatus.ORDERED, now=current_time
    )
    await session.commit()
    await session.refresh(order, attribute_names=["items", "events"])

    return _to_order_out(order, restaurant.name)


async def get_order(
    session: AsyncSession,
    user: User,
    order_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> OrderOut:
    """Fetch a single order scoped to `user`, advancing the lazy simulator first."""
    order = (
        await session.scalars(
            select(Order).where(Order.id == order_id, Order.user_id == user.id)
        )
    ).first()
    if order is None:
        _raise_code(ErrorCode.NOT_FOUND, f"Order '{order_id}' was not found.")
        raise AssertionError("unreachable")

    await advance_order_if_needed(session, order, now=now)
    rest = await session.get(Restaurant, order.restaurant_id)
    return _to_order_out(order, rest.name if rest else None)


async def list_orders(
    session: AsyncSession,
    user: User,
    *,
    limit: int = 20,
) -> list[OrderOut]:
    """List the authenticated user's orders newest-first with fresh simulated statuses."""
    orders = list(
        (
            await session.scalars(
                select(Order)
                .where(Order.user_id == user.id)
                .order_by(Order.placed_at.desc())
                .limit(limit)
            )
        ).all()
    )
    if not orders:
        return []

    rest_ids = {o.restaurant_id for o in orders}
    rests = list(
        (await session.scalars(select(Restaurant).where(Restaurant.id.in_(rest_ids)))).all()
    )
    rest_names = {r.id: r.name for r in rests}

    await advance_orders_batch(session, orders)
    results: list[OrderOut] = [
        _to_order_out(order, rest_names.get(order.restaurant_id)) for order in orders
    ]
    return results


async def cancel_order(
    session: AsyncSession,
    user: User,
    order_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> CancelOrderOut:
    """Cancel an order belonging to `user` if lifecycle still permits."""
    order = (
        await session.scalars(
            select(Order).where(Order.id == order_id, Order.user_id == user.id)
        )
    ).first()
    if order is None:
        _raise_code(ErrorCode.NOT_FOUND, f"Order '{order_id}' was not found.")
        raise AssertionError("unreachable")

    current_time = now or datetime.now(tz=UTC)
    await advance_order_if_needed(session, order, now=current_time)

    if not can_cancel(order.status):
        _raise_code(
            ErrorCode.ORDER_NOT_CANCELLABLE,
            f"Order cannot be cancelled once it is {order.status}.",
            details={"order_id": str(order.id), "status": order.status},
        )

    order.status = OrderStatus.CANCELLED.value
    order.cancelled_at = current_time
    order.events.append(OrderEvent(status=OrderStatus.CANCELLED.value, at=current_time))
    await session.commit()
    await session.refresh(order, attribute_names=["items", "events"])

    return CancelOrderOut(
        id=order.id,
        status=order.status,
        cancelled_at=current_time,
        message="Order cancelled successfully.",
    )
