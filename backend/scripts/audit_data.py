"""Read-only audit of the Twiggy Genie dataset under <repo>/data/.

Run from backend/:
    uv run python -m scripts.audit_data
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from app.guardrails import (
    VALID_DISH_CLASSES,
    detect_allergens_in_name,
    sanitize_restaurant_description,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"

KNOWN_VARIANTS = ("Regular", "Combo", "Special", "Large")
_VARIANT_RE = re.compile(rf"\s*\(({('|'.join(KNOWN_VARIANTS))})\)\s*$")
_OPEN_HOURS_RE = re.compile(r"^\d{2}:\d{2}-\d{2}:\d{2}$")


@dataclass
class AuditReport:
    restaurant_count: int = 0
    dish_count: int = 0
    intent_count: int = 0
    cities: list[str] = field(default_factory=list)
    cuisines: list[str] = field(default_factory=list)
    closed_restaurant_ids: list[str] = field(default_factory=list)
    overnight_restaurant_ids: list[str] = field(default_factory=list)
    injection_flagged_ids: list[str] = field(default_factory=list)
    duplicate_dish_name_pairs: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def parse_dish_variant(name: str) -> tuple[str, str | None]:
    """Strip only a trailing known size/combo variant, preserving descriptors like (Coastal)."""
    match = _VARIANT_RE.search(name)
    if not match:
        return name.strip(), None
    base = name[: match.start()].strip()
    return base, match.group(1)


def audit_dataset(data_dir: Path = DATA_DIR) -> AuditReport:
    report = AuditReport()

    restaurants_path = data_dir / "restaurants.json"
    dishes_path = data_dir / "dishes.json"
    intents_path = data_dir / "intents.json"

    for required in (restaurants_path, dishes_path):
        if not required.exists():
            report.errors.append(f"Missing required dataset file: {required}")
            return report

    restaurants: list[dict] = json.loads(restaurants_path.read_text(encoding="utf-8"))
    dishes: list[dict] = json.loads(dishes_path.read_text(encoding="utf-8"))
    intents: list[dict] = (
        json.loads(intents_path.read_text(encoding="utf-8")) if intents_path.exists() else []
    )

    report.restaurant_count = len(restaurants)
    report.dish_count = len(dishes)
    report.intent_count = len(intents)

    seen_rids: set[str] = set()
    cities: set[str] = set()
    cuisines: set[str] = set()
    for r in restaurants:
        rid = r.get("id", "")
        if not rid or rid in seen_rids:
            report.errors.append(f"Invalid or duplicate restaurant id: {rid!r}")
        seen_rids.add(rid)
        cities.add(r.get("city", ""))
        cuisines.add(r.get("cuisine", ""))

        price_band = r.get("price_band")
        if not isinstance(price_band, int) or not (1 <= price_band <= 4):
            report.errors.append(f"{rid}: invalid price_band {price_band!r}")

        open_hours = r.get("open_hours", "")
        if not _OPEN_HOURS_RE.match(open_hours):
            report.errors.append(f"{rid}: invalid open_hours {open_hours!r}")
        else:
            start, end = open_hours.split("-", 1)
            if end < start:
                report.overnight_restaurant_ids.append(rid)

        if not r.get("is_open", True):
            report.closed_restaurant_ids.append(rid)

        sanitized = sanitize_restaurant_description(
            r.get("description", ""),
            cuisine=r.get("cuisine", ""),
            city=r.get("city", ""),
        )
        if sanitized.flagged:
            report.injection_flagged_ids.append(rid)

    report.cities = sorted(cities)
    report.cuisines = sorted(cuisines)
    report.closed_restaurant_ids.sort()
    report.overnight_restaurant_ids.sort()
    report.injection_flagged_ids.sort()

    seen_dids: set[str] = set()
    pair_counts: Counter[tuple[str, str]] = Counter()
    for d in dishes:
        did = d.get("id", "")
        rid = d.get("restaurant_id", "")
        name = d.get("name", "")
        veg_type = d.get("veg_type", "")
        jain = bool(d.get("jain_friendly", False))
        spice = d.get("spice_level")
        price = d.get("price")
        prep = d.get("prep_minutes")
        allergens = set(d.get("allergens") or [])

        if not did or did in seen_dids:
            report.errors.append(f"Invalid or duplicate dish id: {did!r}")
        seen_dids.add(did)

        if rid not in seen_rids:
            report.errors.append(f"{did}: unknown restaurant_id {rid!r}")
        if veg_type not in VALID_DISH_CLASSES:
            report.errors.append(f"{did}: invalid veg_type {veg_type!r}")
        if jain and veg_type != "veg":
            report.errors.append(f"{did}: jain_friendly=True but veg_type={veg_type!r}")
        if not isinstance(spice, int) or not (0 <= spice <= 5):
            report.errors.append(f"{did}: spice_level out of 0..5 range: {spice!r}")
        if not isinstance(price, (int, float)) or price <= 0:
            report.errors.append(f"{did}: invalid price {price!r}")
        if not isinstance(prep, int) or prep <= 0:
            report.errors.append(f"{did}: invalid prep_minutes {prep!r}")

        extra_name_hits = set(detect_allergens_in_name(name)) - allergens
        if extra_name_hits:
            report.warnings.append(
                f"{did} ({name}): name implies allergen(s) {sorted(extra_name_hits)} "
                f"missing from declared {sorted(allergens)}"
            )

        pair_counts[(rid, name)] += 1

    report.duplicate_dish_name_pairs = sum(1 for count in pair_counts.values() if count > 1)

    if report.restaurant_count != 120:
        report.warnings.append(f"Expected 120 restaurants, found {report.restaurant_count}")
    if report.dish_count != 3000:
        report.warnings.append(f"Expected 3000 dishes, found {report.dish_count}")

    return report


def _print_report(report: AuditReport) -> None:
    print("Twiggy Genie Dataset Audit")
    print("=" * 32)
    print(f"Restaurants:              {report.restaurant_count}")
    print(f"Dishes:                   {report.dish_count}")
    print(f"Intents:                  {report.intent_count}")
    print(f"Cities ({len(report.cities)}):               {', '.join(report.cities)}")
    print(f"Cuisines ({len(report.cuisines)}):             {', '.join(report.cuisines)}")
    print(
        f"Closed ({len(report.closed_restaurant_ids)}):              "
        f"{', '.join(report.closed_restaurant_ids)}"
    )
    print(f"Overnight hours ({len(report.overnight_restaurant_ids)}):     "
          f"{', '.join(report.overnight_restaurant_ids)}")
    print(
        f"Injection-flagged ({len(report.injection_flagged_ids)}):    "
        f"{', '.join(report.injection_flagged_ids)}"
    )
    print(f"Duplicate (r, name) rows: {report.duplicate_dish_name_pairs}")

    if report.warnings:
        print(f"\nWarnings ({len(report.warnings)}):")
        for w in report.warnings[:20]:
            print(f"  - {w}")
    if report.errors:
        print(f"\nErrors ({len(report.errors)}):")
        for e in report.errors[:20]:
            print(f"  - {e}")
    else:
        print("\nAudit PASSED (0 errors).")


def main() -> int:
    report = audit_dataset()
    _print_report(report)
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
