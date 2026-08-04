"""
Script: import_hanoi_kiengiang.py

Insert-only import of Ha Noi.csv and Kien Giang.csv into the `venues` table.

Unlike replace_venues_from_csv.py, this script does NOT truncate the table —
it only ADDS venues that aren't already present, deduped by
data_sources->>'google_place_id' (same dedup key convention as
import_google_scraper.py). Existing venues (all other cities, and anything
already imported from these two files on a prior run) are left untouched.

Reuses the exact CSV → Venue field-mapping/parsing logic from
replace_venues_from_csv.py (build_venue, _sanitize_row) so behavior for
shared fields (address parsing, price parsing, image handling, etc.) stays
consistent with how the rest of the dataset was imported.

Usage:
    cd backend
    venv\\Scripts\\python scripts\\import_hanoi_kiengiang.py --dry-run
    venv\\Scripts\\python scripts\\import_hanoi_kiengiang.py
"""

import argparse
import asyncio
import csv
import os
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy import text
from app.db.session import AsyncSessionLocal
from app.models.models import Venue
from scripts.replace_venues_from_csv import build_venue, _sanitize_row

DATA_DIR = Path(__file__).parent.parent.parent / "data"

CSV_FILES = {
    "Ha Noi.csv": "Hanoi",
    "Kien Giang.csv": "Kien Giang",
}

BATCH_SIZE = 200


async def _load_existing_place_ids(db) -> set[str]:
    """All google_place_id values already in the DB, across every city —
    matches import_google_scraper.py's dedup semantics (skip existing
    venues regardless of which prior import/city they came from)."""
    result = await db.execute(
        text("SELECT data_sources->>'google_place_id' FROM venues WHERE data_sources ? 'google_place_id'")
    )
    return {row[0] for row in result.all() if row[0]}


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Preview counts only, write nothing")
    args = parser.parse_args()

    missing = [f for f in CSV_FILES if not (DATA_DIR / f).exists()]
    if missing:
        print(f"[WARN] File not found, will skip: {missing}")

    async with AsyncSessionLocal() as db:
        existing_place_ids = await _load_existing_place_ids(db)
        print(f"Existing venues with a google_place_id: {len(existing_place_ids)}\n")

        total_inserted = 0
        total_dup_skipped = 0
        total_invalid_skipped = 0

        for filename, city_default in CSV_FILES.items():
            csv_path = DATA_DIR / filename
            if not csv_path.exists():
                continue

            print(f"{'='*55}")
            print(f"Import: {filename}  ->  city default: {city_default}")
            print(f"{'='*55}")

            batch: list[Venue] = []
            file_inserted = 0
            file_dup = 0
            file_invalid = 0
            city_counter: Counter[str] = Counter()

            with open(csv_path, newline="", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    venue = build_venue(_sanitize_row(row), city_default)
                    if venue is None:
                        file_invalid += 1
                        continue

                    place_id = (venue.data_sources or {}).get("google_place_id")
                    if place_id and place_id in existing_place_ids:
                        file_dup += 1
                        continue
                    if place_id:
                        existing_place_ids.add(place_id)  # dedupe within this CSV too

                    city_counter[venue.city] += 1
                    file_inserted += 1

                    if args.dry_run:
                        continue

                    batch.append(venue)
                    if len(batch) >= BATCH_SIZE:
                        db.add_all(batch)
                        await db.commit()
                        print(f"  committed {file_inserted} so far...")
                        batch = []

            if batch and not args.dry_run:
                db.add_all(batch)
                await db.commit()

            print(f"[Done] would_insert={file_inserted} dup_skipped={file_dup} invalid_skipped={file_invalid}")
            print(f"  city value breakdown (top 10): {city_counter.most_common(10)}\n")

            total_inserted += file_inserted
            total_dup_skipped += file_dup
            total_invalid_skipped += file_invalid

    print("=" * 55)
    mode = "DRY RUN — nothing written" if args.dry_run else "COMMITTED"
    print(f"[{mode}] total would_insert={total_inserted} dup_skipped={total_dup_skipped} invalid_skipped={total_invalid_skipped}")
    print("=" * 55)


if __name__ == "__main__":
    asyncio.run(main())
