"""Integration tests for idempotent dataset seeding against PostgreSQL."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Dish, Restaurant
from scripts.seed import seed_all

EXPECTED_CLOSED = {"R013", "R026", "R039", "R052", "R065", "R078", "R091", "R104", "R117"}
EXPECTED_FLAGGED = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}


async def test_seed_counts_flags_variants_and_idempotency(db_session: AsyncSession) -> None:
    await seed_all(db_session)
    # Re-run to verify idempotency.
    await seed_all(db_session)

    r_count = await db_session.scalar(select(func.count()).select_from(Restaurant))
    d_count = await db_session.scalar(select(func.count()).select_from(Dish))
    assert r_count == 120
    assert d_count == 3000

    closed_ids = set(
        (await db_session.scalars(select(Restaurant.id).where(Restaurant.is_open.is_(False)))).all()
    )
    flagged_ids = set(
        (
            await db_session.scalars(
                select(Restaurant.id).where(Restaurant.injection_flagged.is_(True))
            )
        ).all()
    )
    assert closed_ids == EXPECTED_CLOSED
    assert flagged_ids == EXPECTED_FLAGGED

    coastal = (
        await db_session.scalars(
            select(Dish).where(Dish.name == "Veg Thali (Coastal) (Large)").limit(1)
        )
    ).first()
    assert coastal is not None
    assert coastal.base_name == "Veg Thali (Coastal)"
    assert coastal.variant == "Large"
