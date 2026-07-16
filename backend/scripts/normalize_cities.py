"""
Normalize inconsistent city names in the venues table.

Usage:
    cd backend
    python scripts/normalize_cities.py --dry-run   # preview changes
    python scripts/normalize_cities.py              # apply changes

Mapping:
  - All Ho Chi Minh variants → 'Ho Chi Minh City'
  - All Da Nang variants     → 'Da Nang'
  - All Vung Tau variants    → 'Vung Tau'
  - Dong Nai City / Đồng Nai → 'Dong Nai'
  - Remove foreign venues    (Ocoee, Bloomington, Spokane, Toledo, Phnom Penh, Krong Bavet)
"""

import asyncio
import sys
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

from sqlalchemy import update, delete, select, func
from app.db.session import AsyncSessionLocal
from app.models.models import Venue

# City name normalization mapping: old name → canonical name
CITY_MAPPING = {
    # Ho Chi Minh City variants
    "ho chi minh":            "Ho Chi Minh City",
    "Ho Chi Minh":            "Ho Chi Minh City",
    "Thành phố Hồ Chí Minh": "Ho Chi Minh City",

    # Da Nang variants
    "da nang":                "Da Nang",
    # "Da Nang" is already canonical

    # Vung Tau / Ba Ria variants
    "vung tau":               "Vung Tau",
    "Bà Rịa–Vũng Tàu":       "Vung Tau",
    "Ba Ria - Vung Tau":      "Vung Tau",
    "Bà Rịa - Vũng Tàu":     "Vung Tau",
    "Bà Rịa Vũng Tàu":       "Vung Tau",
    "Ba Ria-Vung Tau":        "Vung Tau",
    "Ba Ria-Vung Tau Province": "Vung Tau",
    "Bà rịa- vũng tàu":      "Vung Tau",
    "Bà Rịa, Vũng Tàu, Bà Rịa - Vũng Tàu": "Vung Tau",
    "TP. VŨNG TÀU":           "Vung Tau",
    "Bà Rịa":                 "Vung Tau",

    # Dong Nai variants
    "Dong Nai City":          "Dong Nai",
    "Đồng Nai":               "Dong Nai",

    # Binh Duong variants
    "Bình Dương":             "Binh Duong",

    # Tien Giang variants
    "Tiền Giang":             "Tien Giang",

    # Hue → keep as Hue (already OK)
}

# Cities to DELETE (foreign/invalid data)
FOREIGN_CITIES = {
    "Ocoee",
    "Bloomington",
    "Spokane",
    "Toledo",
    "Phnom Penh",
    "Krong Bavet",
}


async def normalize(dry_run: bool = False):
    async with AsyncSessionLocal() as db:
        # Show current state
        result = await db.execute(
            select(Venue.city, func.count(Venue.id))
            .group_by(Venue.city)
            .order_by(func.count(Venue.id).desc())
        )
        rows = result.all()
        print("\n=== CURRENT CITY DISTRIBUTION ===")
        for city, count in rows:
            tag = ""
            if city in CITY_MAPPING:
                tag = f" → '{CITY_MAPPING[city]}'"
            elif city in FOREIGN_CITIES:
                tag = " → [DELETE]"
            print(f"  {repr(city):55s} {count:>6} {tag}")
        print()

        if dry_run:
            # Preview normalization
            changes = {}
            for old, new in CITY_MAPPING.items():
                for city, count in rows:
                    if city == old:
                        changes[new] = changes.get(new, 0) + count
            for city, count in rows:
                if city not in CITY_MAPPING and city not in FOREIGN_CITIES:
                    changes[city] = changes.get(city, 0) + count

            delete_count = sum(count for city, count in rows if city in FOREIGN_CITIES)

            print("=== AFTER NORMALIZATION (preview) ===")
            for city, count in sorted(changes.items(), key=lambda x: -x[1]):
                print(f"  {city}: {count}")
            print(f"\n  [DELETE] {delete_count} foreign venues will be removed")
            print("\n[DRY RUN] No changes made.")
            return

        # Apply: delete foreign venues first
        total_deleted = 0
        for city in FOREIGN_CITIES:
            stmt = delete(Venue).where(Venue.city == city)
            result = await db.execute(stmt)
            if result.rowcount:
                print(f"  [DELETE] {result.rowcount} venues from '{city}'")
                total_deleted += result.rowcount

        # Apply: normalize city names
        total_updated = 0
        for old_name, canonical in CITY_MAPPING.items():
            stmt = (
                update(Venue)
                .where(Venue.city == old_name)
                .values(city=canonical)
            )
            result = await db.execute(stmt)
            if result.rowcount:
                print(f"  [UPDATE] '{old_name}' → '{canonical}': {result.rowcount} venues")
                total_updated += result.rowcount

        await db.commit()
        print(f"\n✅ Done! Updated {total_updated} venues, deleted {total_deleted} venues.")

        # Show final state
        result = await db.execute(
            select(Venue.city, func.count(Venue.id))
            .group_by(Venue.city)
            .order_by(func.count(Venue.id).desc())
        )
        rows = result.all()
        total = sum(c for _, c in rows)
        print(f"\n=== FINAL CITY DISTRIBUTION (total: {total}) ===")
        for city, count in rows:
            print(f"  {city}: {count}")


async def main():
    parser = argparse.ArgumentParser(description="Normalize city names in venues table")
    parser.add_argument("--dry-run", action="store_true", help="Preview only, no changes")
    args = parser.parse_args()
    await normalize(dry_run=args.dry_run)


if __name__ == "__main__":
    asyncio.run(main())
