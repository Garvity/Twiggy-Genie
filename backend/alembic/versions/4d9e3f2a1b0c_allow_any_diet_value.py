"""allow any dietary preference value on users.diet check constraint

Revision ID: 4d9e3f2a1b0c
Revises: 3c8b2d1f4a6e
Create Date: 2026-12-25 18:00:00.000000

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4d9e3f2a1b0c"
down_revision: str | Sequence[str] | None = "3c8b2d1f4a6e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Expand ck_users_diet_valid to allow 'any' alongside existing diet values."""
    op.drop_constraint("diet_valid", "users", type_="check")
    op.create_check_constraint(
        "diet_valid",
        "users",
        "diet IN ('any', 'veg', 'eggetarian', 'jain', 'nonveg')",
    )


def downgrade() -> None:
    """Revert ck_users_diet_valid back to the original four diet values."""
    op.execute("UPDATE users SET diet = 'nonveg' WHERE diet = 'any'")
    op.drop_constraint("diet_valid", "users", type_="check")
    op.create_check_constraint(
        "diet_valid",
        "users",
        "diet IN ('veg', 'eggetarian', 'jain', 'nonveg')",
    )
