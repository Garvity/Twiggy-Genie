"""Drop legacy users.is_eval sandbox flag column."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "7a3c4d5e6f70"
down_revision: str | None = "6f2b3c4d5e6f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("users", "is_eval")


def downgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_eval", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
