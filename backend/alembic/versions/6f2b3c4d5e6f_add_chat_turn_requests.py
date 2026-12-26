"""add chat_turn_requests table for idempotent chat retries

Revision ID: 6f2b3c4d5e6f
Revises: 5e1a2b3c4d5e
Create Date: 2026-12-26 13:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6f2b3c4d5e6f"
down_revision: str | Sequence[str] | None = "5e1a2b3c4d5e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create chat_turn_requests table with RLS enabled."""
    op.create_table(
        "chat_turn_requests",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=False),
        sa.Column("thread_id", sa.String(length=128), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="IN_PROGRESS", nullable=False),
        sa.Column(
            "events",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("mutated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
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
            "status IN ('IN_PROGRESS', 'COMPLETED', 'FAILED')",
            name=op.f("ck_chat_turn_requests_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_chat_turn_requests_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "request_id", name=op.f("pk_chat_turn_requests")),
    )
    op.create_index(
        op.f("ix_chat_turn_requests_thread_id"),
        "chat_turn_requests",
        ["thread_id"],
        unique=False,
    )
    op.execute("ALTER TABLE chat_turn_requests ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Drop chat_turn_requests table."""
    op.drop_index(op.f("ix_chat_turn_requests_thread_id"), table_name="chat_turn_requests")
    op.drop_table("chat_turn_requests")
