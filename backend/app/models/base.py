"""Declarative base, naming convention, shared enums and a timestamp mixin."""
from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Diet(StrEnum):
    ANY = "any"
    VEG = "veg"
    EGGETARIAN = "eggetarian"
    JAIN = "jain"
    NONVEG = "nonveg"


class DietClass(StrEnum):
    VEG = "veg"
    EGG = "egg"
    NONVEG = "nonveg"


class CartStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ORDERED = "ORDERED"
    ABANDONED = "ABANDONED"


class GroupOrderStatus(StrEnum):
    OPEN = "OPEN"
    ORDERED = "ORDERED"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"


class OrderStatus(StrEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


# The forward lifecycle the simulator walks through (CANCELLED is a side exit).
ORDER_FLOW = (
    OrderStatus.PLACED,
    OrderStatus.ACCEPTED,
    OrderStatus.PREPARING,
    OrderStatus.OUT_FOR_DELIVERY,
    OrderStatus.DELIVERED,
)


def in_list(column: str, enum_cls: type[StrEnum]) -> str:
    """Build a SQL `column IN (...)` check from an enum."""
    values = ", ".join(f"'{member.value}'" for member in enum_cls)
    return f"{column} IN ({values})"