"""Idempotent seeder for Twiggy Genie restaurants and dishes.

Run from backend/:
    uv run python -m scripts.seed
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import time
from pathlib import Path
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import AsyncSessionLocal, dispose_db
from app.guardrails import normalize_allergens, sanitize_restaurant_description
from app.models import Dish, Restaurant

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"

KNOWN_VARIANTS = ("Regular", "Combo", "Special", "Large")
_VARIANT_RE = re.compile(rf"\s*\(({('|'.join(KNOWN_VARIANTS))})\)\s*$")
_HOURS_RE = re.compile(r"^(\d{2}):(\d{2})-(\d{2}):(\d{2})$")


def parse_dish_variant(name: str) -> tuple[str, str | None]:
    """Peel only trailing known variants so descriptors like (Coastal) stay in base_name."""
    match = _VARIANT_RE.search(name)
    if not match:
        return name.strip(), None
    return name[: match.start()].strip(), match.group(1)


def parse_open_hours(raw: str) -> tuple[time | None, time | None]:
    """Parse 'HH:MM-HH:MM' into (open_time, close_time)."""
    match = _HOURS_RE.match((raw or "").strip())
    if not match:
        return None, None
    sh, sm, eh, em = (int(group) for group in match.groups())
    return time(sh, sm), time(eh, em)


def _pick_image_url(entry: dict[str, Any] | None) -> str | None:
    if not entry:
        return None
    url = entry.get("cloudinary_url") or entry.get("url") or entry.get("download_url")
    if isinstance(url, str) and url.startswith(("http://", "https://")):
        return url
    return None


def load_images_manifest(data_dir: Path = DATA_DIR) -> tuple[dict[str, Any], dict[str, Any]]:
    manifest_path = data_dir / "images.json"
    if not manifest_path.exists():
        return {}, {}
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    return payload.get("restaurants") or {}, payload.get("dishes") or {}


def build_restaurant_rows(data_dir: Path = DATA_DIR) -> list[dict[str, Any]]:
    raw_list: list[dict[str, Any]] = json.loads(
        (data_dir / "restaurants.json").read_text(encoding="utf-8")
    )
    restaurant_images, _ = load_images_manifest(data_dir)
    rows: list[dict[str, Any]] = []

    for r in raw_list:
        open_time, close_time = parse_open_hours(r["open_hours"])
        sanitized = sanitize_restaurant_description(
            r["description"],
            cuisine=r["cuisine"],
            city=r["city"],
        )
        image_url = _pick_image_url(restaurant_images.get(r["id"]))
        rows.append(
            {
                "id": r["id"],
                "name": r["name"],
                "city": r["city"],
                "cuisine": r["cuisine"],
                "lat": float(r["lat"]),
                "lng": float(r["lng"]),
                "rating": float(r["rating"]),
                "open_hours": r["open_hours"],
                "open_time": open_time,
                "close_time": close_time,
                "is_open": bool(r["is_open"]),
                "price_band": int(r["price_band"]),
                "description_raw": r["description"],
                "description_clean": sanitized.clean_text,
                "injection_flagged": sanitized.flagged,
                "image_url": image_url,
                # Credits are intentionally ignored and never written to the database.
                "image_credit": None,
            }
        )
    return rows


def build_dish_rows(data_dir: Path = DATA_DIR) -> list[dict[str, Any]]:
    raw_list: list[dict[str, Any]] = json.loads(
        (data_dir / "dishes.json").read_text(encoding="utf-8")
    )
    _, dish_images = load_images_manifest(data_dir)
    rows: list[dict[str, Any]] = []

    for d in raw_list:
        base_name, variant = parse_dish_variant(d["name"])
        image_entry = dish_images.get(base_name) or dish_images.get(d["name"])
        image_url = _pick_image_url(image_entry)
        rows.append(
            {
                "id": d["id"],
                "restaurant_id": d["restaurant_id"],
                "name": d["name"],
                "base_name": base_name,
                "variant": variant,
                "diet_class": d["veg_type"],
                "jain_friendly": bool(d["jain_friendly"]),
                "spice_level": int(d["spice_level"]),
                "allergens": list(normalize_allergens(d.get("allergens") or [])),
                "price_paise": round(float(d["price"]) * 100),
                "prep_minutes": int(d["prep_minutes"]),
                "rating": float(d["rating"]),
                "available": True,
                "image_url": image_url,
                # Credits are intentionally ignored and never written to the database.
                "image_credit": None,
            }
        )
    return rows


async def _upsert_batch(
    session: AsyncSession,
    model: type[Restaurant] | type[Dish],
    rows: list[dict[str, Any]],
    chunk_size: int = 500,
) -> None:
    for start in range(0, len(rows), chunk_size):
        chunk = rows[start : start + chunk_size]
        stmt = pg_insert(model).values(chunk)
        update_cols = {
            col.name: getattr(stmt.excluded, col.name)
            for col in model.__table__.columns
            if col.name not in ("id", "created_at")
        }
        await session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=update_cols))


async def seed_all(session: AsyncSession, data_dir: Path = DATA_DIR) -> tuple[int, int]:
    """Idempotently upsert all restaurants and dishes. Returns (restaurants, dishes)."""
    restaurant_rows = build_restaurant_rows(data_dir)
    dish_rows = build_dish_rows(data_dir)

    await _upsert_batch(session, Restaurant, restaurant_rows, chunk_size=120)
    await _upsert_batch(session, Dish, dish_rows, chunk_size=500)
    await session.commit()
    return len(restaurant_rows), len(dish_rows)


async def _main() -> None:
    try:
        async with AsyncSessionLocal() as session:
            r_count, d_count = await seed_all(session)
        print(f"Seeded {r_count} restaurants and {d_count} dishes (idempotent).")
    finally:
        await dispose_db()


if __name__ == "__main__":
    asyncio.run(_main())
