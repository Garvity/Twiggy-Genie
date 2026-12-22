"""add firebase_uid to users

Revision ID: 2a9f4c1d8e7b
Revises: 15db15faea35
Create Date: 2026-12-22 18:45:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "2a9f4c1d8e7b"
down_revision: str | Sequence[str] | None = "15db15faea35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add nullable unique firebase_uid column to users."""
    op.add_column("users", sa.Column("firebase_uid", sa.String(length=128), nullable=True))
    op.create_unique_constraint(op.f("uq_users_firebase_uid"), "users", ["firebase_uid"])


def downgrade() -> None:
    """Remove firebase_uid column from users."""
    op.drop_constraint(op.f("uq_users_firebase_uid"), "users", type_="unique")
    op.drop_column("users", "firebase_uid")
