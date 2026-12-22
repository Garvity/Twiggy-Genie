"""Users and their safety profile (diet, allergens, budget, address)."""
import uuid

from sqlalchemy import Boolean, CheckConstraint, Float, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Diet, TimestampMixin, in_list


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Linked Firebase Auth user id (nullable for eval users).
    firebase_uid: Mapped[str | None] = mapped_column(String(128), unique=True)
    # Eval users have no email or password, so both are nullable.
    email: Mapped[str | None] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(120), default="Guest")

    address: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    city: Mapped[str] = mapped_column(String(60))

    # Default is the strictest common diet, so a missing value fails closed.
    diet: Mapped[str] = mapped_column(
        String(12), default=Diet.VEG.value, server_default=Diet.VEG.value
    )
    allergens: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    default_budget_paise: Mapped[int] = mapped_column(
        Integer, default=50000, server_default=text("50000")
    )
    is_eval: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )

    __table_args__ = (
        CheckConstraint(in_list("diet", Diet), name="diet_valid"),
        CheckConstraint("default_budget_paise >= 0", name="budget_non_negative"),
    )