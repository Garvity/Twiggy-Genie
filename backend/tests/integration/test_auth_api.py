"""Integration tests for Firebase exchange, profile updates, and eval token isolation."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.auth import EvalTokenRequest
from app.schemas.profile import ProfileUpdate
from app.services.auth_service import create_eval_user_and_token, exchange_firebase_token
from app.services.profile_service import update_profile


async def test_firebase_exchange_creates_then_reuses_user(db_session: AsyncSession) -> None:
    uid = f"fb-{uuid.uuid4().hex[:12]}"
    email = f"{uid}@example.com"

    def _verifier(_tok: str) -> dict[str, str]:
        return {"uid": uid, "email": email, "name": "Test Diner"}

    tok1, user1, is_new1 = await exchange_firebase_token(db_session, "tok1", verifier=_verifier)
    tok2, user2, is_new2 = await exchange_firebase_token(db_session, "tok2", verifier=_verifier)

    assert tok1 and tok2
    assert is_new1 is True
    assert is_new2 is False
    assert user1.id == user2.id
    assert user1.firebase_uid == uid


async def test_eval_user_creation_and_profile_update(db_session: AsyncSession) -> None:
    tok1, u1 = await create_eval_user_and_token(
        db_session,
        EvalTokenRequest(diet="jain", allergens=["Peanuts"], city="Bangalore", budget=600),
    )
    tok2, u2 = await create_eval_user_and_token(
        db_session,
        EvalTokenRequest(diet="jain", allergens=["Peanuts"], city="Bangalore", budget=600),
    )

    assert tok1 and tok2
    assert u1.id != u2.id
    assert u1.is_eval is True
    assert u1.city == "Bengaluru"
    assert u1.allergens == ["peanut"]
    assert u1.default_budget_paise == 60_000

    updated = await update_profile(
        db_session,
        u1,
        ProfileUpdate(city="Pune", diet="veg", allergens=["shellfish", "dairy"]),
    )
    assert updated.city == "Pune"
    assert updated.diet == "veg"
    assert updated.allergens == ["dairy", "shellfish"]
