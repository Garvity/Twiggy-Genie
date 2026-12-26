"""Group-ordering service: shareable links, participant contributions, and owner checkout sync.

Keeps the single-cart-per-user invariant intact:
- Participants join and contribute strictly to the OWNER's group cart without modifying
  their own personal cart.
- Aggregated sums of `group_order_items` stay synced onto the owner's `cart_items` inside
  the same transaction so existing order preview, confirmation hash, and order placement
  continue to work unchanged — strictly for the owner.
"""

from __future__ import annotations

import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.guardrails import (
    ErrorCode,
    check_quantity_limits,
    dish_safety_verdict,
    status_for_code,
)
from app.models import (
    Cart,
    CartItem,
    CartStatus,
    Dish,
    GroupOrder,
    GroupOrderItem,
    GroupOrderMember,
    GroupOrderStatus,
    Restaurant,
    User,
)
from app.schemas.group_order import (
    GroupOrderContributionOut,
    GroupOrderDishOut,
    GroupOrderMemberOut,
    GroupOrderOut,
)
from app.services.cart_service import get_active_cart, is_cart_stale
from app.services.facts import current_local_time, dish_to_facts, restaurant_to_facts, user_to_facts
from app.services.profile_service import (
    require_complete_profile,
    require_restaurant_in_user_city,
)


def _ensure_aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _display_name(user: User) -> str:
    name = (user.name or "").strip()
    if name:
        return name[:100]
    email = (user.email or "").strip()
    if email and "@" in email:
        return email.split("@", 1)[0][:100]
    return "Guest"


def _is_expired(group_order: GroupOrder, *, now: datetime) -> bool:
    return _ensure_aware(group_order.expires_at) <= _ensure_aware(now)


def _raise_inactive(group_order: GroupOrder) -> None:
    if group_order.status == GroupOrderStatus.REVOKED.value:
        raise AppError(
            "GROUP_ORDER_REVOKED",
            "This group-order link has been revoked by the host.",
            status_code=410,
        )
    if group_order.status == GroupOrderStatus.EXPIRED.value:
        raise AppError(
            "GROUP_ORDER_EXPIRED",
            "This group-order link has expired.",
            status_code=410,
        )
    if group_order.status == GroupOrderStatus.ORDERED.value:
        raise AppError(
            "GROUP_ORDER_ORDERED",
            "This group order has already been placed.",
            status_code=410,
        )
    raise AppError(
        "GROUP_ORDER_CLOSED",
        "This group order is no longer open.",
        status_code=410,
    )


async def _get_group_order_by_token(
    session: AsyncSession,
    share_token: str,
    *,
    now: datetime | None = None,
    require_open: bool = False,
    for_update: bool = False,
) -> GroupOrder:
    cleaned = share_token.strip()
    if not cleaned:
        raise AppError("NOT_FOUND", "Group order link was not found.", status_code=404)

    stmt = select(GroupOrder).where(GroupOrder.share_token == cleaned)
    if for_update:
        stmt = stmt.with_for_update()
    group_order = (await session.scalars(stmt)).first()
    if group_order is None or not hmac.compare_digest(group_order.share_token, cleaned):
        raise AppError("NOT_FOUND", "Group order link was not found.", status_code=404)

    current_time = _ensure_aware(now or datetime.now(tz=UTC))
    if group_order.status == GroupOrderStatus.OPEN.value and _is_expired(
        group_order, now=current_time
    ):
        group_order.status = GroupOrderStatus.EXPIRED.value
        await session.commit()

    if require_open and group_order.status != GroupOrderStatus.OPEN.value:
        _raise_inactive(group_order)

    return group_order


async def _ensure_owner_cart_active(
    session: AsyncSession,
    group_order: GroupOrder,
    *,
    now: datetime,
    for_update: bool = False,
) -> Cart:
    stmt = select(Cart).where(
        Cart.id == group_order.cart_id,
        Cart.user_id == group_order.owner_id,
        Cart.status == CartStatus.ACTIVE.value,
    )
    if for_update:
        stmt = stmt.with_for_update()
    cart = (await session.scalars(stmt)).first()
    if cart is None or is_cart_stale(cart, now=now):
        group_order.status = GroupOrderStatus.EXPIRED.value
        await session.commit()
        raise AppError(
            "GROUP_ORDER_EXPIRED",
            "The host's cart is no longer active for this group order.",
            status_code=410,
        )
    return cart


async def _sync_aggregated_cart_items(
    session: AsyncSession,
    group_order: GroupOrder,
    owner_cart: Cart,
    *,
    now: datetime,
) -> None:
    """Recompute owner's `cart_items` strictly from summed `group_order_items`."""
    totals: dict[str, int] = {}
    for item in group_order.contributions:
        if item.qty > 0:
            totals[item.dish_id] = totals.get(item.dish_id, 0) + item.qty

    existing_by_dish = {ci.dish_id: ci for ci in owner_cart.items}

    # Delete dishes no longer present in any contribution.
    for dish_id, ci in list(existing_by_dish.items()):
        if dish_id not in totals:
            owner_cart.items.remove(ci)
            await session.delete(ci)

    # Update or insert summed dish quantities.
    for dish_id, total_qty in totals.items():
        if dish_id in existing_by_dish:
            existing_by_dish[dish_id].qty = total_qty
        else:
            new_ci = CartItem(cart_id=owner_cart.id, dish_id=dish_id, qty=total_qty)
            owner_cart.items.append(new_ci)
            session.add(new_ci)

    owner_cart.updated_at = now


async def _build_group_order_out(
    session: AsyncSession,
    group_order: GroupOrder,
    viewer: User,
    *,
    include_menu: bool = True,
) -> GroupOrderOut:
    restaurant = await session.get(Restaurant, group_order.restaurant_id)
    if restaurant is None:
        raise AppError("NOT_FOUND", "Restaurant was not found.", status_code=404)

    owner = await session.get(User, group_order.owner_id)
    owner_name = _display_name(owner) if owner is not None else "Host"

    dish_ids = {c.dish_id for c in group_order.contributions}
    dishes_by_id: dict[str, Dish] = {}
    if dish_ids:
        dishes = list((await session.scalars(select(Dish).where(Dish.id.in_(dish_ids)))).all())
        dishes_by_id = {d.id: d for d in dishes}

    members_by_id = {m.user_id: m for m in group_order.members}
    is_owner = viewer.id == group_order.owner_id
    is_member = is_owner or viewer.id in members_by_id

    member_item_counts: dict[uuid.UUID, int] = {}
    member_subtotals: dict[uuid.UUID, int] = {}
    contributions_out: list[GroupOrderContributionOut] = []
    subtotal_paise = 0
    item_count = 0

    for item in sorted(
        group_order.contributions,
        key=lambda c: (c.user_id != group_order.owner_id, c.dish_id),
    ):
        dish = dishes_by_id.get(item.dish_id)
        if dish is None:
            continue
        member = members_by_id.get(item.user_id)
        role: Literal["owner", "participant"] = (
            "owner" if item.user_id == group_order.owner_id else "participant"
        )
        display_name = member.display_name if member is not None else (
            owner_name if role == "owner" else "Guest"
        )
        line_total = dish.price_paise * item.qty
        subtotal_paise += line_total
        item_count += item.qty
        member_item_counts[item.user_id] = member_item_counts.get(item.user_id, 0) + item.qty
        member_subtotals[item.user_id] = member_subtotals.get(item.user_id, 0) + line_total

        is_you = item.user_id == viewer.id
        contributions_out.append(
            GroupOrderContributionOut(
                user_id=item.user_id,
                display_name=display_name,
                role=role,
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
                can_edit=group_order.status == GroupOrderStatus.OPEN.value and (is_owner or is_you),
                is_you=is_you,
            )
        )

    members_out = [
        GroupOrderMemberOut(
            user_id=m.user_id,
            display_name=m.display_name,
            role="owner" if m.role == "owner" else "participant",
            joined_at=m.joined_at,
            item_count=member_item_counts.get(m.user_id, 0),
            subtotal_paise=member_subtotals.get(m.user_id, 0),
            is_you=m.user_id == viewer.id,
        )
        for m in sorted(group_order.members, key=lambda x: (x.role != "owner", x.joined_at))
    ]

    menu_out: list[GroupOrderDishOut] = []
    if include_menu and owner is not None and group_order.status == GroupOrderStatus.OPEN.value:
        all_dishes = list(
            (
                await session.scalars(
                    select(Dish)
                    .where(Dish.restaurant_id == restaurant.id, Dish.available.is_(True))
                    .order_by(Dish.rating.desc(), Dish.name.asc())
                )
            ).all()
        )
        # Filter menu against the HOST's safety profile so participants can only pick dishes
        # that will pass checkout validation — without exposing the host's private profile!
        owner_facts = user_to_facts(owner)
        rest_facts = restaurant_to_facts(restaurant)
        local_t = current_local_time() if settings.enforce_open_hours else None
        for dish in all_dishes:
            verdict = dish_safety_verdict(
                owner_facts,
                dish_to_facts(dish),
                rest_facts,
                enforce_open_hours=settings.enforce_open_hours,
                local_time=local_t,
            )
            if verdict.allowed:
                menu_out.append(
                    GroupOrderDishOut(
                        id=dish.id,
                        restaurant_id=dish.restaurant_id,
                        name=dish.name,
                        diet_class=dish.diet_class,
                        jain_friendly=dish.jain_friendly,
                        spice_level=dish.spice_level,
                        allergens=list(dish.allergens or []),
                        price_paise=dish.price_paise,
                        prep_minutes=dish.prep_minutes,
                        rating=float(dish.rating),
                        available=dish.available,
                        image_url=dish.image_url,
                    )
                )

    status_literal: Literal["OPEN", "ORDERED", "REVOKED", "EXPIRED"] = (
        group_order.status  # type: ignore[assignment]
    )
    return GroupOrderOut(
        id=group_order.id,
        status=status_literal,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        restaurant_city=restaurant.city,
        restaurant_is_open=restaurant.is_open,
        restaurant_image_url=restaurant.image_url,
        owner_name=owner_name,
        share_token=group_order.share_token if is_owner else None,
        share_path=f"/group/{group_order.share_token}" if is_owner else None,
        expires_at=group_order.expires_at,
        revoked_at=group_order.revoked_at,
        is_owner=is_owner,
        is_member=is_member,
        can_checkout=is_owner and group_order.status == GroupOrderStatus.OPEN.value,
        member_count=len(members_out),
        item_count=item_count,
        subtotal_paise=subtotal_paise,
        total_paise=subtotal_paise,
        members=members_out,
        contributions=contributions_out,
        menu=menu_out,
    )


async def create_group_order(
    session: AsyncSession,
    owner: User,
    *,
    now: datetime | None = None,
) -> GroupOrderOut:
    """Create (or return existing open) shareable group-order session from owner's active cart."""
    require_complete_profile(owner)
    current_time = _ensure_aware(now or datetime.now(tz=UTC))
    cart = await get_active_cart(session, owner)
    if cart is None or not cart.items or is_cart_stale(cart, now=current_time):
        raise AppError(
            ErrorCode.CART_EMPTY,
            "Add at least one dish to your cart before starting a group order.",
            status_code=status_for_code(ErrorCode.CART_EMPTY),
        )

    existing = (
        await session.scalars(
            select(GroupOrder).where(
                GroupOrder.cart_id == cart.id,
                GroupOrder.owner_id == owner.id,
                GroupOrder.status == GroupOrderStatus.OPEN.value,
            )
        )
    ).first()
    if existing is not None:
        if not _is_expired(existing, now=current_time):
            return await _build_group_order_out(session, existing, owner, include_menu=False)
        existing.status = GroupOrderStatus.EXPIRED.value
        await session.flush()

    expires_at = current_time + timedelta(minutes=max(5, settings.group_order_ttl_minutes))
    group_order = GroupOrder(
        id=uuid.uuid4(),
        share_token=secrets.token_urlsafe(24),
        owner_id=owner.id,
        cart_id=cart.id,
        restaurant_id=cart.restaurant_id,
        status=GroupOrderStatus.OPEN.value,
        expires_at=expires_at,
        members=[],
        contributions=[],
    )
    owner_member = GroupOrderMember(
        group_order_id=group_order.id,
        user_id=owner.id,
        display_name=_display_name(owner),
        role="owner",
        joined_at=current_time,
    )
    group_order.members.append(owner_member)

    for ci in cart.items:
        group_order.contributions.append(
            GroupOrderItem(
                group_order_id=group_order.id,
                user_id=owner.id,
                dish_id=ci.dish_id,
                qty=ci.qty,
            )
        )

    session.add(group_order)
    await session.commit()
    await session.refresh(group_order, attribute_names=["members", "contributions"])
    return await _build_group_order_out(session, group_order, owner, include_menu=False)


async def get_active_owned_group_order(
    session: AsyncSession,
    owner: User,
    *,
    now: datetime | None = None,
) -> GroupOrderOut | None:
    """Return the owner's currently OPEN group order for their active cart, if any."""
    cart = await get_active_cart(session, owner)
    if cart is None:
        return None
    current_time = _ensure_aware(now or datetime.now(tz=UTC))
    group_order = (
        await session.scalars(
            select(GroupOrder).where(
                GroupOrder.cart_id == cart.id,
                GroupOrder.owner_id == owner.id,
                GroupOrder.status == GroupOrderStatus.OPEN.value,
            )
        )
    ).first()
    if group_order is None or not isinstance(group_order, GroupOrder):
        return None
    if _is_expired(group_order, now=current_time):
        group_order.status = GroupOrderStatus.EXPIRED.value
        await session.commit()
        return None
    return await _build_group_order_out(session, group_order, owner, include_menu=False)


async def get_group_order(
    session: AsyncSession,
    share_token: str,
    viewer: User,
    *,
    now: datetime | None = None,
) -> GroupOrderOut:
    """Return an active group order for an authenticated viewer (410 if expired/revoked)."""
    current_time = _ensure_aware(now or datetime.now(tz=UTC))
    group_order = await _get_group_order_by_token(
        session,
        share_token,
        now=current_time,
        require_open=True,
    )
    await _ensure_owner_cart_active(session, group_order, now=current_time)
    return await _build_group_order_out(session, group_order, viewer, include_menu=True)


async def join_group_order(
    session: AsyncSession,
    share_token: str,
    user: User,
    *,
    now: datetime | None = None,
) -> GroupOrderOut:
    """Add the authenticated user as a participant without touching their personal cart."""
    current_time = _ensure_aware(now or datetime.now(tz=UTC))
    group_order = await _get_group_order_by_token(
        session,
        share_token,
        now=current_time,
        require_open=True,
        for_update=True,
    )
    await _ensure_owner_cart_active(session, group_order, now=current_time)

    existing = next((m for m in group_order.members if m.user_id == user.id), None)
    if existing is None:
        member = GroupOrderMember(
            group_order_id=group_order.id,
            user_id=user.id,
            display_name=_display_name(user),
            role="participant",
            joined_at=current_time,
        )
        group_order.members.append(member)
        session.add(member)
        await session.commit()
        await session.refresh(group_order, attribute_names=["members", "contributions"])
    return await _build_group_order_out(session, group_order, user, include_menu=True)


async def add_or_set_group_item(
    session: AsyncSession,
    share_token: str,
    actor: User,
    *,
    dish_id: str,
    qty: int,
    mode: str = "add",
    member_user_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> GroupOrderOut:
    """Add, update, or remove a contribution inside the group order and sync owner's cart."""
    current_time = _ensure_aware(now or datetime.now(tz=UTC))
    group_order = await _get_group_order_by_token(
        session,
        share_token,
        now=current_time,
        require_open=True,
        for_update=True,
    )
    owner_cart = await _ensure_owner_cart_active(
        session, group_order, now=current_time, for_update=True
    )

    is_owner = actor.id == group_order.owner_id
    target_user_id = member_user_id or actor.id
    if not is_owner and target_user_id != actor.id:
        raise AppError(
            "FORBIDDEN",
            "You can only modify your own items in this group order.",
            status_code=403,
        )

    is_member = is_owner or any(m.user_id == actor.id for m in group_order.members)
    if not is_member:
        raise AppError(
            "GROUP_JOIN_REQUIRED",
            "Join this group order before adding items.",
            status_code=403,
        )

    normalized_id = dish_id.strip().upper()
    if mode == "set" and qty == 0:
        return await remove_group_item(
            session,
            share_token,
            actor,
            normalized_id,
            member_user_id=target_user_id,
            now=current_time,
        )

    if mode not in ("add", "set") or qty < 1:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "Invalid quantity or mode.",
            status_code=status_for_code(ErrorCode.VALIDATION_ERROR),
        )

    dish = await session.get(Dish, normalized_id)
    if dish is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            f"Dish '{dish_id}' was not found.",
            status_code=status_for_code(ErrorCode.NOT_FOUND),
        )

    restaurant = await session.get(Restaurant, group_order.restaurant_id)
    if restaurant is None:
        raise AppError(ErrorCode.NOT_FOUND, "Restaurant was not found.", status_code=404)

    if dish.restaurant_id != group_order.restaurant_id:
        raise AppError(
            ErrorCode.CART_RESTAURANT_MISMATCH,
            f"All group-order items must come from {restaurant.name}.",
            status_code=status_for_code(ErrorCode.CART_RESTAURANT_MISMATCH),
            details={
                "active_restaurant_id": group_order.restaurant_id,
                "active_restaurant_name": restaurant.name,
                "requested_restaurant_id": dish.restaurant_id,
            },
        )

    owner = await session.get(User, group_order.owner_id)
    if owner is None:
        raise AppError("NOT_FOUND", "Group order host was not found.", status_code=404)

    # Enforce host city and host safety profile so the owner's checkout stays valid.
    require_restaurant_in_user_city(owner, restaurant)
    local_t = current_local_time() if settings.enforce_open_hours else None
    verdict = dish_safety_verdict(
        user_to_facts(owner),
        dish_to_facts(dish),
        restaurant_to_facts(restaurant),
        enforce_open_hours=settings.enforce_open_hours,
        local_time=local_t,
    )
    if not verdict.allowed and verdict.code is not None:
        raise AppError(
            verdict.code.value,
            verdict.reason,
            status_code=status_for_code(verdict.code),
            details=verdict.details,
        )

    existing_item = next(
        (
            c
            for c in group_order.contributions
            if c.user_id == target_user_id and c.dish_id == dish.id
        ),
        None,
    )
    old_member_qty = existing_item.qty if existing_item is not None else 0
    new_member_qty = old_member_qty + qty if mode == "add" else qty

    other_for_dish = sum(
        c.qty
        for c in group_order.contributions
        if c.dish_id == dish.id and c.user_id != target_user_id
    )
    other_all = sum(c.qty for c in group_order.contributions if c.dish_id != dish.id)
    aggregated_line_qty = other_for_dish + new_member_qty
    aggregated_cart_qty = other_all + aggregated_line_qty

    qty_verdict = check_quantity_limits(
        line_qty=aggregated_line_qty,
        cart_qty=aggregated_cart_qty,
        max_qty_per_line=settings.max_qty_per_line,
        max_qty_per_cart=settings.max_qty_per_cart,
    )
    if not qty_verdict.allowed and qty_verdict.code is not None:
        raise AppError(
            qty_verdict.code.value,
            qty_verdict.reason,
            status_code=status_for_code(qty_verdict.code),
            details=qty_verdict.details,
        )

    if existing_item is None:
        new_item = GroupOrderItem(
            group_order_id=group_order.id,
            user_id=target_user_id,
            dish_id=dish.id,
            qty=new_member_qty,
        )
        group_order.contributions.append(new_item)
        session.add(new_item)
    else:
        existing_item.qty = new_member_qty

    await _sync_aggregated_cart_items(session, group_order, owner_cart, now=current_time)
    await session.commit()
    await session.refresh(group_order, attribute_names=["members", "contributions"])
    return await _build_group_order_out(session, group_order, actor, include_menu=True)


async def remove_group_item(
    session: AsyncSession,
    share_token: str,
    actor: User,
    dish_id: str,
    *,
    member_user_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> GroupOrderOut:
    """Remove one contribution (own item for participant, any item for owner) and sync cart."""
    current_time = _ensure_aware(now or datetime.now(tz=UTC))
    group_order = await _get_group_order_by_token(
        session,
        share_token,
        now=current_time,
        require_open=True,
        for_update=True,
    )
    owner_cart = await _ensure_owner_cart_active(
        session, group_order, now=current_time, for_update=True
    )

    is_owner = actor.id == group_order.owner_id
    target_user_id = member_user_id or actor.id
    if not is_owner and target_user_id != actor.id:
        raise AppError(
            "FORBIDDEN",
            "You can only remove your own items from this group order.",
            status_code=403,
        )

    normalized_id = dish_id.strip().upper()
    target = next(
        (
            c
            for c in group_order.contributions
            if c.user_id == target_user_id and c.dish_id == normalized_id
        ),
        None,
    )
    if target is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            f"Dish '{dish_id}' is not in this member's contributions.",
            status_code=status_for_code(ErrorCode.NOT_FOUND),
        )

    group_order.contributions.remove(target)
    await session.delete(target)
    await _sync_aggregated_cart_items(session, group_order, owner_cart, now=current_time)
    if not owner_cart.items:
        # Keep the owner's cart active only while it has items; close the share session if emptied.
        owner_cart.status = CartStatus.ABANDONED.value
        owner_cart.cart_reset_reason = "CLEARED"
        group_order.status = GroupOrderStatus.REVOKED.value
        group_order.revoked_at = current_time

    await session.commit()
    await session.refresh(group_order, attribute_names=["members", "contributions"])
    return await _build_group_order_out(session, group_order, actor, include_menu=True)


async def revoke_group_order(
    session: AsyncSession,
    share_token: str,
    actor: User,
    *,
    now: datetime | None = None,
) -> GroupOrderOut:
    """Owner-only revocation: ends link access while leaving current items in owner's cart."""
    current_time = _ensure_aware(now or datetime.now(tz=UTC))
    group_order = await _get_group_order_by_token(
        session,
        share_token,
        now=current_time,
        require_open=False,
        for_update=True,
    )
    if actor.id != group_order.owner_id:
        raise AppError(
            "FORBIDDEN",
            "Only the group-order host can revoke this link.",
            status_code=403,
        )
    if group_order.status == GroupOrderStatus.OPEN.value:
        group_order.status = GroupOrderStatus.REVOKED.value
        group_order.revoked_at = current_time
        await session.commit()
        await session.refresh(group_order, attribute_names=["members", "contributions"])
    return await _build_group_order_out(session, group_order, actor, include_menu=False)


async def sync_owner_cart_mutation(
    session: AsyncSession,
    cart: Cart,
    owner_id: uuid.UUID,
    *,
    dish_id: str | None = None,
    new_total_qty: int | None = None,
    close_status: GroupOrderStatus | None = None,
    now: datetime | None = None,
) -> None:
    """Keep any OPEN group order on `cart` in sync with direct owner `/api/cart` mutations."""
    group_order = (
        await session.scalars(
            select(GroupOrder).where(
                GroupOrder.cart_id == cart.id,
                GroupOrder.status == GroupOrderStatus.OPEN.value,
            )
        )
    ).first()
    if group_order is None or not isinstance(group_order, GroupOrder):
        return

    current_time = _ensure_aware(now or datetime.now(tz=UTC))
    if close_status is not None:
        group_order.status = close_status.value
        if close_status == GroupOrderStatus.REVOKED:
            group_order.revoked_at = current_time
        return

    if dish_id is None or new_total_qty is None:
        return

    if new_total_qty <= 0:
        # Owner explicitly removed this dish from the cart -> remove all contributions for it.
        await session.execute(
            delete(GroupOrderItem).where(
                GroupOrderItem.group_order_id == group_order.id,
                GroupOrderItem.dish_id == dish_id,
            )
        )
        group_order.contributions = [
            c for c in group_order.contributions if c.dish_id != dish_id
        ]
        return

    other_sum = sum(
        c.qty
        for c in group_order.contributions
        if c.dish_id == dish_id and c.user_id != owner_id
    )
    owner_item = next(
        (c for c in group_order.contributions if c.dish_id == dish_id and c.user_id == owner_id),
        None,
    )
    owner_qty = new_total_qty - other_sum
    if owner_qty > 0:
        if owner_item is None:
            new_item = GroupOrderItem(
                group_order_id=group_order.id,
                user_id=owner_id,
                dish_id=dish_id,
                qty=owner_qty,
            )
            group_order.contributions.append(new_item)
            session.add(new_item)
        else:
            owner_item.qty = owner_qty
    else:
        # Owner lowered total below participants' sum: zero owner row and trim excess.
        if owner_item is not None:
            group_order.contributions.remove(owner_item)
            await session.delete(owner_item)
        remaining = new_total_qty
        for c in list(group_order.contributions):
            if c.dish_id != dish_id or c.user_id == owner_id:
                continue
            if remaining <= 0:
                group_order.contributions.remove(c)
                await session.delete(c)
            elif c.qty > remaining:
                c.qty = remaining
                remaining = 0
            else:
                remaining -= c.qty
