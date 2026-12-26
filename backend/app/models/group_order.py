"""Group-ordering sessions, members, and per-participant cart contributions."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, GroupOrderStatus, TimestampMixin, in_list


class GroupOrder(TimestampMixin, Base):
    __tablename__ = "group_orders"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    share_token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    cart_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("carts.id", ondelete="CASCADE"), index=True
    )
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    status: Mapped[str] = mapped_column(
        String(12),
        default=GroupOrderStatus.OPEN.value,
        server_default=GroupOrderStatus.OPEN.value,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    members: Mapped[list[GroupOrderMember]] = relationship(
        back_populates="group_order", cascade="all, delete-orphan", lazy="selectin"
    )
    contributions: Mapped[list[GroupOrderItem]] = relationship(
        back_populates="group_order", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        CheckConstraint(in_list("status", GroupOrderStatus), name="status_valid"),
        Index(
            "uq_group_orders_one_open_per_cart",
            "cart_id",
            unique=True,
            postgresql_where=text("status = 'OPEN'"),
        ),
    )


class GroupOrderMember(Base):
    __tablename__ = "group_order_members"

    group_order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("group_orders.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    display_name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(16), default="participant")
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    group_order: Mapped[GroupOrder] = relationship(back_populates="members")

    __table_args__ = (
        CheckConstraint("role IN ('owner', 'participant')", name="role_valid"),
    )


class GroupOrderItem(Base):
    __tablename__ = "group_order_items"

    group_order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("group_orders.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    qty: Mapped[int] = mapped_column(Integer)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    group_order: Mapped[GroupOrder] = relationship(back_populates="contributions")

    __table_args__ = (
        CheckConstraint("qty BETWEEN 1 AND 100", name="qty_valid"),
    )
