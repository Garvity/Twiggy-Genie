"""Saved delivery addresses per user (multi-address book synced to User default fields)."""

import uuid

from sqlalchemy import Boolean, Float, ForeignKey, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class UserAddress(TimestampMixin, Base):
    __tablename__ = "user_addresses"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    label: Mapped[str] = mapped_column(String(20), default="Home", server_default="Home")
    flat_no: Mapped[str] = mapped_column(String(120))
    building: Mapped[str] = mapped_column(String(160), default="", server_default="")
    street: Mapped[str] = mapped_column(String(200), default="", server_default="")
    area: Mapped[str] = mapped_column(String(160))
    landmark: Mapped[str] = mapped_column(String(200), default="", server_default="")
    pincode: Mapped[str] = mapped_column(String(12), default="", server_default="")
    city: Mapped[str] = mapped_column(String(60))
    phone: Mapped[str] = mapped_column(String(30))
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_default: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )

    def format_display(self) -> str:
        """Build a clean single-line address string synced onto users.address."""
        parts = [
            p.strip()
            for p in (
                self.flat_no,
                self.building,
                self.street,
                self.area,
                f"near {self.landmark}" if self.landmark.strip() else "",
                self.city,
                self.pincode,
            )
            if p and p.strip()
        ]
        return ", ".join(parts)
