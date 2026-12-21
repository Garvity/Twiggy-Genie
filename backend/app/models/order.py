"""Orders, their item snapshots, lifecycle events and post-delivery feedback."""
import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, OrderStatus, TimestampMixin, in_list


class Order(TimestampMixin, Base):
    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    # The consumed confirmation. Evals use it to prove no order skipped preview.
    confirmation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("order_confirmations.id"), unique=True
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default=OrderStatus.PLACED.value,
        server_default=OrderStatus.PLACED.value,
    )

    # total = subtotal + delivery_fee - discount (fee and discount stay 0 until pricing is added).
    subtotal_paise: Mapped[int] = mapped_column(Integer)
    delivery_fee_paise: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    discount_paise: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    total_paise: Mapped[int] = mapped_column(Integer)
    coupon_code: Mapped[str | None] = mapped_column(String(40))

    # Copy of the address at order time: {"address", "lat", "lng", "city"}.
    address_snapshot: Mapped[dict] = mapped_column(JSONB)
    eta_minutes: Mapped[int] = mapped_column(Integer)

    placed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str | None] = mapped_column(String(80))

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", lazy="selectin"
    )
    events: Mapped[list["OrderEvent"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="OrderEvent.at",
    )

    __table_args__ = (
        CheckConstraint(in_list("status", OrderStatus), name="status_valid"),
        CheckConstraint("total_paise >= 0", name="total_non_negative"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_orders_user_idempotency"),
        Index("ix_orders_user_placed_at", "user_id", "placed_at"),
    )


class OrderItem(Base):
    """Snapshot of name and price at order time, so history never changes."""

    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    name: Mapped[str] = mapped_column(String(160))
    unit_price_paise: Mapped[int] = mapped_column(Integer)
    qty: Mapped[int] = mapped_column(Integer)

    order: Mapped["Order"] = relationship(back_populates="items")

    __table_args__ = (CheckConstraint("qty > 0", name="qty_positive"),)


class OrderEvent(Base):
    """One row per status reached. Source for track_order and the SSE stream."""

    __tablename__ = "order_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(20))
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    order: Mapped["Order"] = relationship(back_populates="events")

    __table_args__ = (
        CheckConstraint(in_list("status", OrderStatus), name="status_valid"),
        # Lets the simulator insert each transition once (ON CONFLICT DO NOTHING).
        UniqueConstraint("order_id", "status", name="uq_order_events_order_status"),
    )


class OrderFeedback(Base):
    """Rating for a delivered order. Comments are untrusted text, sanitized before saving."""

    __tablename__ = "order_feedback"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    rating: Mapped[int] = mapped_column(Integer)
    tags: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    comment_clean: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_valid"),
        UniqueConstraint("order_id", "user_id", name="uq_order_feedback_order_user"),
    )