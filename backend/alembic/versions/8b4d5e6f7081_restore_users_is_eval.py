"""Restore users.is_eval column for POST /api/eval/token automated test contract."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "8b4d5e6f7081"
down_revision: str | None = "7a3c4d5e6f70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_eval", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("users", "is_eval")
