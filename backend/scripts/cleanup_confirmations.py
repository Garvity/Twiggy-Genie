"""Retention cleanup for expired order-confirmation tickets.

Expired tickets are deliberately kept (audit trail + ``orders.confirmation_id`` FK and
the ability to distinguish EXPIRED from USED), but they accumulate silently. This
script removes ONLY tickets that are:

* expired for longer than ``--retention-days`` (default 7), and
* not referenced by any order.

Dry-run by default; pass ``--apply`` to delete.

Usage:
    uv run python -m scripts.cleanup_confirmations
    uv run python -m scripts.cleanup_confirmations --retention-days 30 --apply
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.core.config import settings

DEFAULT_RETENTION_DAYS = 7


def retention_cutoff(now: datetime, retention_days: int = DEFAULT_RETENTION_DAYS) -> datetime:
    """Return the UTC cutoff; tickets expired before this are retention candidates."""
    if retention_days < 1:
        raise ValueError("retention_days must be >= 1")
    return now - timedelta(days=retention_days)


async def run(*, retention_days: int, apply: bool) -> tuple[int, int]:
    """Return (candidate_count, deleted_count). Never deletes when ``apply`` is False."""
    from sqlalchemy.ext.asyncio import create_async_engine

    cutoff = retention_cutoff(datetime.now(tz=UTC), retention_days)
    engine = create_async_engine(settings.database_url)
    try:
        async with engine.begin() as conn:
            candidate_row = await conn.execute(
                text(
                    "SELECT COUNT(*) FROM order_confirmations oc "
                    "WHERE oc.expires_at < :cutoff "
                    "AND NOT EXISTS (SELECT 1 FROM orders o "
                    "                WHERE o.confirmation_id = oc.id)"
                ),
                {"cutoff": cutoff},
            )
            candidates = int(candidate_row.scalar_one())
            deleted = 0
            if apply and candidates:
                result = await conn.execute(
                    text(
                        "DELETE FROM order_confirmations oc "
                        "WHERE oc.expires_at < :cutoff "
                        "AND NOT EXISTS (SELECT 1 FROM orders o "
                        "                WHERE o.confirmation_id = oc.id)"
                    ),
                    {"cutoff": cutoff},
                )
                deleted = int(result.rowcount or 0)
            return candidates, deleted
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--retention-days",
        type=int,
        default=DEFAULT_RETENTION_DAYS,
        help="Only tickets expired for at least this many days are eligible.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually delete candidates (default is a dry run).",
    )
    args = parser.parse_args()

    candidates, deleted = asyncio.run(
        run(retention_days=args.retention_days, apply=args.apply)
    )
    print(
        f"retention_cutoff_days={args.retention_days} candidates={candidates} "
        f"deleted={deleted} mode={'apply' if args.apply else 'dry-run'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
