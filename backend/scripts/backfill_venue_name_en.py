"""
Script: backfill_venue_name_en.py

Điền cột `venues.name_en` cho các venue đã tồn tại trong DB, bằng cách
đối chiếu `data_sources->>'google_place_id'` (đã lưu sẵn khi import, giá trị
duy nhất theo từng địa điểm thật trên Google Maps) với cột `place_id` +
`title_en` trong các file CSV nguồn gốc ở thư mục data/.

Lưu ý: cột `input_id` trong CSV KHÔNG unique theo dòng (chỉ ~9.9k giá trị
duy nhất trên 34k dòng ở ho-chi-minh.csv — có vẻ là id của batch/job scrape,
không phải id của từng địa điểm) nên không được dùng làm khóa đối chiếu.

Chỉ UPDATE tại chỗ — không đụng đến id/quan hệ khoá ngoại của venue
(proposal_venues, user_favorites...), khác với replace_venues_from_csv.py
vốn xóa sạch rồi tạo lại toàn bộ bảng.

Cách dùng:
    cd d:\\Code\\BONDAI\\backend
    python scripts/backfill_venue_name_en.py --dry-run
    python scripts/backfill_venue_name_en.py
"""

import asyncio
import sys
import os
import csv
import argparse
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy import select
from app.db.session import AsyncSessionLocal
from app.models.models import Venue

DATA_DIR = Path(__file__).parent.parent.parent / "data"

CSV_FILES = ["ho-chi-minh.csv", "ba-ria-vung-tau.csv", "da-nang.csv"]


def load_place_id_to_name_en() -> dict[str, str]:
    """Read all source CSVs and build {place_id: title_en} for non-empty title_en."""
    mapping: dict[str, str] = {}
    for filename in CSV_FILES:
        csv_path = DATA_DIR / filename
        if not csv_path.exists():
            print(f"[SKIP] Không tìm thấy: {csv_path}")
            continue
        with open(csv_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            count = 0
            for row in reader:
                place_id = (row.get("place_id") or "").strip()
                title_en = (row.get("title_en") or "").strip()
                if place_id and title_en:
                    mapping[place_id] = title_en
                    count += 1
        print(f"  {filename}: {count} dòng có title_en")
    return mapping


async def main(dry_run: bool) -> None:
    mapping = load_place_id_to_name_en()
    print(f"\nTổng cộng {len(mapping)} place_id có title_en trong dataset.\n")
    if not mapping:
        print("Không có gì để backfill.")
        return

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Venue).where(Venue.name_en.is_(None))
        )
        venues = result.scalars().all()
        print(f"Có {len(venues)} venue trong DB đang thiếu name_en.")

        updated = 0
        for v in venues:
            place_id = (v.data_sources or {}).get("google_place_id")
            if not place_id:
                continue
            name_en = mapping.get(place_id)
            if not name_en:
                continue
            if dry_run:
                print(f"  [DRY RUN] {v.name!r} -> name_en={name_en!r}")
            else:
                v.name_en = name_en
            updated += 1

        if not dry_run and updated:
            await db.commit()

        print(f"\n{'[DRY RUN] Sẽ cập nhật' if dry_run else 'Đã cập nhật'} {updated}/{len(venues)} venue.")
        if updated < len(venues):
            print(f"{len(venues) - updated} venue không tìm thấy title_en tương ứng trong dataset (google_place_id không khớp hoặc dataset không có title_en cho venue đó).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backfill venues.name_en từ dataset CSV gốc")
    parser.add_argument("--dry-run", action="store_true", help="Chỉ in ra, không ghi DB")
    args = parser.parse_args()

    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except AttributeError:
            pass

    asyncio.run(main(args.dry_run))
