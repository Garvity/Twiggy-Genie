"""Restaurants and dishes, seeded from the provided dataset. Money is in paise."""
from datetime import time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Time,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, DietClass, TimestampMixin, in_list


class Restaurant(TimestampMixin, Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)  # R001
    name: Mapped[str] = mapped_column(String(120))
    city: Mapped[str] = mapped_column(String(60), index=True)
    cuisine: Mapped[str] = mapped_column(String(60), index=True)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    rating: Mapped[float] = mapped_column(Float)
    open_hours: Mapped[str] = mapped_column(String(20))  # "10:00-23:00" or "18:00-02:00"
    open_time: Mapped[time | None] = mapped_column(Time)
    close_time: Mapped[time | None] = mapped_column(Time)
    is_open: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    price_band: Mapped[int] = mapped_column(SmallInteger)

    # Raw text is stored but never returned by tools. Only the clean one is.
    description_raw: Mapped[str] = mapped_column(Text)
    description_clean: Mapped[str] = mapped_column(Text)
    injection_flagged: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )

    image_url: Mapped[str | None] = mapped_column(Text)
    image_credit: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("price_band BETWEEN 1 AND 4", name="price_band_valid"),
        # Needs: CREATE EXTENSION IF NOT EXISTS pg_trgm (in migration 0001).
        Index(
            "ix_restaurants_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
    )


class Dish(TimestampMixin, Base):
    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)  # D0001
    restaurant_id: Mapped[str] = mapped_column(
        ForeignKey("restaurants.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(160))  # "Rava Upma (Large)"
    base_name: Mapped[str] = mapped_column(String(120))  # "Rava Upma"
    variant: Mapped[str | None] = mapped_column(String(30))  # "Large", "Combo", ...

    diet_class: Mapped[str] = mapped_column(String(10))  # veg | egg | nonveg
    jain_friendly: Mapped[bool] = mapped_column(Boolean)
    spice_level: Mapped[int] = mapped_column(SmallInteger)  # 0 to 5
    allergens: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'")
    )
    price_paise: Mapped[int] = mapped_column(Integer, index=True)
    prep_minutes: Mapped[int] = mapped_column(Integer)
    rating: Mapped[float] = mapped_column(Float)
    available: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))

    image_url: Mapped[str | None] = mapped_column(Text)
    image_credit: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(in_list("diet_class", DietClass), name="diet_class_valid"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="spice_valid"),
        CheckConstraint("price_paise > 0", name="price_positive"),
        CheckConstraint("prep_minutes > 0", name="prep_positive"),
        # Jain food must be vegetarian. Fails closed if the data ever disagrees.
        CheckConstraint("NOT jain_friendly OR diet_class = 'veg'", name="jain_implies_veg"),
        Index("ix_dishes_allergens", "allergens", postgresql_using="gin"),
        Index(
            "ix_dishes_base_name_trgm",
            "base_name",
            postgresql_using="gin",
            postgresql_ops={"base_name": "gin_trgm_ops"},
        ),
    )