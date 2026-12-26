"""add group_orders, group_order_members, and group_order_items tables

Revision ID: 5e1a2b3c4d5e
Revises: 4d9e3f2a1b0c
Create Date: 2026-12-26 10:45:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5e1a2b3c4d5e"
down_revision: str | Sequence[str] | None = "4d9e3f2a1b0c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create group-ordering tables with RLS enabled."""
    op.create_table(
        "group_orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("share_token", sa.String(length=64), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=12), server_default="OPEN", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint(
            "status IN ('OPEN', 'ORDERED', 'REVOKED', 'EXPIRED')",
            name=op.f("ck_group_orders_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["cart_id"],
            ["carts.id"],
            name=op.f("fk_group_orders_cart_id_carts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_group_orders_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["restaurants.id"],
            name=op.f("fk_group_orders_restaurant_id_restaurants"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_group_orders")),
        sa.UniqueConstraint("share_token", name=op.f("uq_group_orders_share_token")),
    )
    op.create_index(op.f("ix_group_orders_cart_id"), "group_orders", ["cart_id"], unique=False)
    op.create_index(op.f("ix_group_orders_owner_id"), "group_orders", ["owner_id"], unique=False)
    op.create_index(
        op.f("ix_group_orders_share_token"), "group_orders", ["share_token"], unique=True
    )
    op.create_index(
        "uq_group_orders_one_open_per_cart",
        "group_orders",
        ["cart_id"],
        unique=True,
        postgresql_where=sa.text("status = 'OPEN'"),
    )

    op.create_table(
        "group_order_members",
        sa.Column("group_order_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(length=100), nullable=False),
        sa.Column("role", sa.String(length=16), server_default="participant", nullable=False),
        sa.Column(
            "joined_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('owner', 'participant')",
            name=op.f("ck_group_order_members_role_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["group_order_id"],
            ["group_orders.id"],
            name=op.f("fk_group_order_members_group_order_id_group_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_group_order_members_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "group_order_id", "user_id", name=op.f("pk_group_order_members")
        ),
    )

    op.create_table(
        "group_order_items",
        sa.Column("group_order_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.String(length=16), nullable=False),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.Column(
            "added_at",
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
        sa.CheckConstraint(
            "qty BETWEEN 1 AND 100",
            name=op.f("ck_group_order_items_qty_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["dish_id"],
            ["dishes.id"],
            name=op.f("fk_group_order_items_dish_id_dishes"),
        ),
        sa.ForeignKeyConstraint(
            ["group_order_id"],
            ["group_orders.id"],
            name=op.f("fk_group_order_items_group_order_id_group_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_group_order_items_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "group_order_id", "user_id", "dish_id", name=op.f("pk_group_order_items")
        ),
    )

    op.execute("ALTER TABLE group_orders ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE group_order_members ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE group_order_items ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Drop group-ordering tables."""
    op.drop_table("group_order_items")
    op.drop_table("group_order_members")
    op.drop_index("uq_group_orders_one_open_per_cart", table_name="group_orders")
    op.drop_index(op.f("ix_group_orders_share_token"), table_name="group_orders")
    op.drop_index(op.f("ix_group_orders_owner_id"), table_name="group_orders")
    op.drop_index(op.f("ix_group_orders_cart_id"), table_name="group_orders")
    op.drop_table("group_orders")
