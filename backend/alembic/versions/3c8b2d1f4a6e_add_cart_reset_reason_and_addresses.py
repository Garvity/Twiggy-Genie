"""add cart_reset_reason to carts and create user_addresses table

Revision ID: 3c8b2d1f4a6e
Revises: 2a9f4c1d8e7b
Create Date: 2026-12-25 14:45:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3c8b2d1f4a6e"
down_revision: str | Sequence[str] | None = "2a9f4c1d8e7b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add cart_reset_reason column to carts and create user_addresses table."""
    op.add_column("carts", sa.Column("cart_reset_reason", sa.String(length=20), nullable=True))

    op.create_table(
        "user_addresses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(length=20), server_default="Home", nullable=False),
        sa.Column("flat_no", sa.String(length=120), nullable=False),
        sa.Column("building", sa.String(length=160), server_default="", nullable=False),
        sa.Column("street", sa.String(length=200), server_default="", nullable=False),
        sa.Column("area", sa.String(length=160), nullable=False),
        sa.Column("landmark", sa.String(length=200), server_default="", nullable=False),
        sa.Column("pincode", sa.String(length=12), server_default="", nullable=False),
        sa.Column("city", sa.String(length=60), nullable=False),
        sa.Column("phone", sa.String(length=30), nullable=False),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lng", sa.Float(), nullable=True),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_addresses_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_addresses")),
    )
    op.create_index(
        op.f("ix_user_addresses_user_id"), "user_addresses", ["user_id"], unique=False
    )
    op.execute("ALTER TABLE user_addresses ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Drop user_addresses table and cart_reset_reason column."""
    op.drop_index(op.f("ix_user_addresses_user_id"), table_name="user_addresses")
    op.drop_table("user_addresses")
    op.drop_column("carts", "cart_reset_reason")
