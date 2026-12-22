"""Authentication service: Firebase ID token exchange and eval-user provisioning."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.firebase import verify_firebase_id_token
from app.core.security import create_access_token
from app.guardrails import ErrorCode, normalize_allergens, normalize_diet, status_for_code
from app.models import User
from app.schemas.auth import EvalTokenRequest
from app.schemas.common import rupees_to_paise
from app.services.geo import city_centroid, normalize_city

FirebaseVerifier = Callable[[str], dict[str, Any]]


async def exchange_firebase_token(
    session: AsyncSession,
    id_token: str,
    *,
    verifier: FirebaseVerifier = verify_firebase_id_token,
) -> tuple[str, User, bool]:
    """Verify a Firebase ID token, upsert the User row, and mint a backend JWT."""
    claims = verifier(id_token)
    firebase_uid = str(claims.get("uid") or claims.get("sub") or "").strip()
    if not firebase_uid:
        raise AppError(
            ErrorCode.UNAUTHORIZED,
            "Firebase token is missing user id claim.",
            status_code=status_for_code(ErrorCode.UNAUTHORIZED),
        )

    email_raw = claims.get("email")
    email = str(email_raw).strip().lower() if email_raw else None
    name_raw = claims.get("name")
    name = (
        str(name_raw).strip()[:120]
        if name_raw
        else (email.split("@", 1)[0][:120] if email else "Guest")
    )

    user = (
        await session.scalars(select(User).where(User.firebase_uid == firebase_uid))
    ).first()
    is_new_user = False

    if user is None and email is not None:
        # Link an existing email-matched account that has not yet been bound to Firebase.
        existing = (await session.scalars(select(User).where(User.email == email))).first()
        if existing is not None:
            if existing.firebase_uid and existing.firebase_uid != firebase_uid:
                raise AppError(
                    ErrorCode.FORBIDDEN,
                    "Email is already linked to a different account.",
                    status_code=status_for_code(ErrorCode.FORBIDDEN),
                )
            existing.firebase_uid = firebase_uid
            user = existing

    if user is None:
        is_new_user = True
        default_city = "Bengaluru"
        coords = city_centroid(default_city)
        user = User(
            firebase_uid=firebase_uid,
            email=email,
            name=name,
            city=default_city,
            lat=coords[0] if coords else None,
            lng=coords[1] if coords else None,
            diet="veg",
            allergens=[],
            default_budget_paise=50_000,
            is_eval=False,
        )
        session.add(user)
    elif name_raw and user.name == "Guest":
        user.name = name

    await session.commit()
    await session.refresh(user)

    token = create_access_token(user.id, kind="user")
    return token, user, is_new_user


async def create_eval_user_and_token(
    session: AsyncSession,
    payload: EvalTokenRequest,
) -> tuple[str, User]:
    """Always create a fresh isolated eval user matching the brief's /api/eval/token contract."""
    city = normalize_city(payload.city) or "Bengaluru"
    coords = (
        (payload.lat, payload.lng)
        if payload.lat is not None and payload.lng is not None
        else city_centroid(city)
    )
    user = User(
        firebase_uid=None,
        email=None,
        password_hash=None,
        name=(payload.name or "Eval User").strip()[:120] or "Eval User",
        address=payload.address,
        city=city,
        lat=coords[0] if coords else None,
        lng=coords[1] if coords else None,
        diet=normalize_diet(payload.diet),
        allergens=list(normalize_allergens(payload.allergens)),
        default_budget_paise=rupees_to_paise(payload.budget),
        is_eval=True,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)

    token = create_access_token(user.id, kind="eval")
    return token, user
