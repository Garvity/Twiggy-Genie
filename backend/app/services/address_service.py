"""Multi-address book service synced onto User default delivery fields."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models import User, UserAddress
from app.schemas.address import AddressCreate, AddressOut, AddressUpdate
from app.services.geo import city_centroid, city_state, normalize_city


def to_address_out(address: UserAddress) -> AddressOut:
    """Serialize a UserAddress row with its single-line formatted display text."""
    return AddressOut(
        id=address.id,
        label=address.label,
        flat_no=address.flat_no,
        building=address.building,
        street=address.street,
        area=address.area,
        landmark=address.landmark,
        pincode=address.pincode,
        city=address.city,
        phone=address.phone,
        lat=address.lat,
        lng=address.lng,
        is_default=address.is_default,
        display_address=address.format_display(),
        state=city_state(address.city),
    )


def _resolve_coords(
    city: str,
    lat: float | None,
    lng: float | None,
) -> tuple[float | None, float | None]:
    if lat is not None and lng is not None:
        return lat, lng
    coords = city_centroid(city)
    if coords is not None:
        return coords
    return lat, lng


def _sync_user_default(user: User, active: UserAddress | None) -> None:
    """Mirror the selected/default address onto users.address/city/lat/lng.

    Keeps /mcp, geo ETA calculations, and confirmation hashes backward compatible.
    """
    if active is None:
        user.address = None
        return
    user.address = active.format_display()
    user.city = active.city
    lat, lng = _resolve_coords(active.city, active.lat, active.lng)
    user.lat = lat
    user.lng = lng


async def _lock_user_row(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Serialize per-user default-address changes via SELECT ... FOR UPDATE."""
    await session.execute(select(User.id).where(User.id == user_id).with_for_update())


async def _fetch_user_addresses(session: AsyncSession, user_id: uuid.UUID) -> list[UserAddress]:
    stmt = (
        select(UserAddress)
        .where(UserAddress.user_id == user_id)
        .order_by(UserAddress.is_default.desc(), UserAddress.created_at.asc())
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def _get_owned_address(
    session: AsyncSession,
    user_id: uuid.UUID,
    address_id: uuid.UUID,
) -> UserAddress:
    stmt = select(UserAddress).where(
        UserAddress.id == address_id,
        UserAddress.user_id == user_id,
    )
    result = await session.execute(stmt)
    address = result.scalar_one_or_none()
    if address is None:
        raise AppError(
            code="ADDRESS_NOT_FOUND",
            message="Saved address not found.",
            status_code=404,
        )
    return address


async def list_addresses(session: AsyncSession, user: User) -> list[AddressOut]:
    rows = await _fetch_user_addresses(session, user.id)
    return [to_address_out(row) for row in rows]


async def create_address(
    session: AsyncSession,
    user: User,
    payload: AddressCreate,
) -> AddressOut:
    await _lock_user_row(session, user.id)
    existing = await _fetch_user_addresses(session, user.id)
    canonical_city = normalize_city(payload.city) or payload.city.strip()
    lat, lng = _resolve_coords(canonical_city, payload.lat, payload.lng)
    make_default = payload.is_default or len(existing) == 0

    if make_default:
        for row in existing:
            row.is_default = False

    address = UserAddress(
        id=uuid.uuid4(),
        user_id=user.id,
        label=payload.label,
        flat_no=payload.flat_no.strip(),
        building=payload.building.strip(),
        street=payload.street.strip(),
        area=payload.area.strip(),
        landmark=payload.landmark.strip(),
        pincode=payload.pincode.strip(),
        city=canonical_city,
        phone=payload.phone.strip(),
        lat=lat,
        lng=lng,
        is_default=make_default,
    )
    session.add(address)
    if make_default:
        _sync_user_default(user, address)

    await session.commit()
    return to_address_out(address)


async def update_address(
    session: AsyncSession,
    user: User,
    address_id: uuid.UUID,
    payload: AddressUpdate,
) -> AddressOut:
    await _lock_user_row(session, user.id)
    fields = payload.model_fields_set
    existing: list[UserAddress] | None = None
    if "is_default" in fields and payload.is_default is True:
        existing = await _fetch_user_addresses(session, user.id)
        address = next((row for row in existing if row.id == address_id), None)
        if address is None:
            raise AppError(
                code="ADDRESS_NOT_FOUND",
                message="Saved address not found.",
                status_code=404,
            )
    else:
        address = await _get_owned_address(session, user.id, address_id)

    if "label" in fields and payload.label is not None:
        address.label = payload.label
    if "flat_no" in fields and payload.flat_no is not None:
        address.flat_no = payload.flat_no.strip()
    if "building" in fields and payload.building is not None:
        address.building = payload.building.strip()
    if "street" in fields and payload.street is not None:
        address.street = payload.street.strip()
    if "area" in fields and payload.area is not None:
        address.area = payload.area.strip()
    if "landmark" in fields and payload.landmark is not None:
        address.landmark = payload.landmark.strip()
    if "pincode" in fields and payload.pincode is not None:
        address.pincode = payload.pincode.strip()
    if "phone" in fields and payload.phone is not None:
        address.phone = payload.phone.strip()

    city_changed = False
    if "city" in fields and payload.city is not None:
        canonical_city = normalize_city(payload.city) or payload.city.strip()
        city_changed = canonical_city != address.city
        address.city = canonical_city

    has_both_coords = (
        "lat" in fields
        and "lng" in fields
        and payload.lat is not None
        and payload.lng is not None
    )
    if city_changed and not has_both_coords:
        address.lat, address.lng = _resolve_coords(address.city, None, None)
    else:
        if "lat" in fields:
            address.lat = payload.lat
        if "lng" in fields:
            address.lng = payload.lng

    if existing is not None:
        for row in existing:
            row.is_default = row.id == address.id
        address.is_default = True

    if address.is_default:
        _sync_user_default(user, address)

    await session.commit()
    return to_address_out(address)


async def select_address(
    session: AsyncSession,
    user: User,
    address_id: uuid.UUID,
) -> AddressOut:
    await _lock_user_row(session, user.id)
    existing = await _fetch_user_addresses(session, user.id)
    target = next((row for row in existing if row.id == address_id), None)
    if target is None:
        raise AppError(
            code="ADDRESS_NOT_FOUND",
            message="Saved address not found.",
            status_code=404,
        )
    for row in existing:
        row.is_default = row.id == target.id
    target.is_default = True
    _sync_user_default(user, target)

    await session.commit()
    return to_address_out(target)


async def delete_address(
    session: AsyncSession,
    user: User,
    address_id: uuid.UUID,
) -> None:
    await _lock_user_row(session, user.id)
    target = await _get_owned_address(session, user.id, address_id)
    was_default = target.is_default
    await session.delete(target)
    await session.flush()

    if was_default:
        remaining = [
            row
            for row in await _fetch_user_addresses(session, user.id)
            if row.id != target.id
        ]
        if remaining:
            replacement = remaining[0]
            replacement.is_default = True
            _sync_user_default(user, replacement)
        else:
            _sync_user_default(user, None)

    await session.commit()
