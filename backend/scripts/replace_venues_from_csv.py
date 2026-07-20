"""
Script: replace_venues_from_csv.py

Xóa toàn bộ dữ liệu cũ trong bảng `venues` và thay thế bằng
dữ liệu từ các file CSV đã qua xử lý trong thư mục data/.

Các cột CSV được map vào model Venue:
    input_id         -> data_sources["input_id"]
    link             -> data_sources["google_maps_url"]
    title            -> name
    title_en         -> name_en
    category         -> venue_types (parsed thành list)
    address          -> address (từ complete_address.street + city)
    phone            -> data_sources["phone"]
    review_rating    -> avg_rating
    latitude         -> latitude
    longitude        -> longitude
    thumbnail        -> image_urls[0] (nếu có)
    images           -> image_urls (thêm vào sau thumbnail)
    tag_location     -> city (fallback nếu complete_address.city rỗng)
    tag_category     -> suitable_activities (parsed thành list)
    place_id         -> data_sources["google_place_id"]
    about            -> amenities + data_sources["about"]
    price_range      -> price_per_person (số VNĐ, parse từ chuỗi khoảng giá) + data_sources["price_range"]
    user_reviews     -> data_sources["user_reviews"]

Cách dùng:
    cd d:\\Code\\BONDAI\\backend
    python scripts/replace_venues_from_csv.py
"""

import asyncio
import sys
import os
import csv
import json
import re
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy import text
from app.db.session import AsyncSessionLocal
from app.models.models import Venue

# ─── Cấu hình ─────────────────────────────────────────────────────────────────

DATA_DIR = Path(__file__).parent.parent.parent / "data"

CSV_FILES = {
    "ho-chi-minh.csv":     "Ho Chi Minh City",
    "ba-ria-vung-tau.csv": "Vung Tau",
    "da-nang.csv":         "Da Nang",
}

BATCH_SIZE = 200  # số record commit mỗi lần


# ─── Helpers ──────────────────────────────────────────────────────────────────

def parse_images(raw: str) -> list[str]:
    """Tách chuỗi URLs ảnh ngăn cách bởi dấu phẩy hoặc JSON array."""
    if not raw or not raw.strip():
        return []
    raw = raw.strip()
    if raw.startswith("["):
        try:
            items = json.loads(raw)
            return [i.strip() for i in items if isinstance(i, str) and i.strip()]
        except Exception:
            pass
    return [u.strip() for u in raw.split(",") if u.strip().startswith("http")]


def parse_category(raw: str) -> list[str]:
    """Chuyển chuỗi category thành list slug."""
    if not raw or not raw.strip():
        return []
    parts = re.split(r"[,|;]+", raw)
    return [p.strip().lower().replace(" ", "_") for p in parts if p.strip()]


def parse_complete_address(raw: str) -> dict:
    """Parse JSON của complete_address."""
    if not raw or not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except Exception:
        return {}


def parse_about(raw: str) -> dict | None:
    """Parse chuỗi about dạng 'Key: val1, val2 | Key2: val3'."""
    if not raw or not raw.strip():
        return None
    result = {}
    for segment in raw.split("|"):
        segment = segment.strip()
        if ":" in segment:
            key, val = segment.split(":", 1)
            items = [v.strip() for v in val.split(",") if v.strip()]
            result[key.strip()] = items
    return result if result else None


def extract_amenities(about_dict: dict | None) -> list[str]:
    """Flatten tất cả values trong about dict thành list amenities."""
    if not about_dict:
        return []
    amenities = []
    for vals in about_dict.values():
        amenities.extend([v.lower().replace(" ", "_") for v in vals])
    return amenities


def safe_float(val: str) -> float | None:
    try:
        return float(val) if val and val.strip() else None
    except ValueError:
        return None


def parse_price_range(price_str: str) -> float | None:
    """
    Parse Google's price_range string to a VND-per-person estimate.
    Examples: "₫1,000,000+" -> 1000000, "₫50,000–200,000" -> 125000 (midpoint),
    "₫1–100,000" / "₫200–500K" (Google's coarse buckets) -> midpoint too.

    NOTE: this used to be entirely missing from build_venue() below — the
    parsed value was never attached to the Venue, so price_per_person was
    None for every single imported row regardless of how much price data the
    CSV actually had (~29% of rows have a price_range value).
    """
    if not price_str or not price_str.strip():
        return None
    cleaned = re.sub(r"[₫\s]", "", price_str)
    is_k = cleaned.rstrip("+").endswith(("K", "k"))
    cleaned = cleaned.rstrip("Kk+")
    range_match = re.search(r"([\d,]+)[–\-]([\d,]+)", cleaned)
    if range_match:
        lo = int(range_match.group(1).replace(",", ""))
        hi = int(range_match.group(2).replace(",", ""))
        val = (lo + hi) / 2
    else:
        single_match = re.search(r"([\d,]+)", cleaned)
        if not single_match:
            return None
        val = float(single_match.group(1).replace(",", ""))
    return val * 1000 if is_k else val


def build_venue(row: dict, city_override: str) -> "Venue | None":
    """Chuyển 1 dòng CSV thành object Venue. Trả None nếu thiếu tên."""
    name = (row.get("title") or "").strip()
    if not name:
        return None
    name_en = (row.get("title_en") or "").strip() or None

    # --- Address & City ---
    complete_address = parse_complete_address(row.get("complete_address", ""))
    city = (
        complete_address.get("city")
        or row.get("tag_location")
        or city_override
    ).strip()
    district = (
        complete_address.get("borough")
        or complete_address.get("state")
        or ""
    ).strip()
    street = (complete_address.get("street") or "").strip()
    address_parts = [p for p in [street, city] if p]
    address = row.get("address") or ", ".join(address_parts) or city_override

    # --- Coordinates ---
    lat = safe_float(row.get("latitude"))
    lng = safe_float(row.get("longitude"))

    # --- Rating ---
    avg_rating = safe_float(row.get("review_rating"))

    # --- Price ---
    price_per_person = parse_price_range(row.get("price_range", ""))

    # --- Images ---
    thumbnail = (row.get("thumbnail") or "").strip()
    extra_images = parse_images(row.get("images", ""))
    all_images: list[str] = []
    if thumbnail.startswith("http"):
        all_images.append(thumbnail)
    all_images.extend([u for u in extra_images if u != thumbnail])

    # --- Categories & Activities ---
    venue_types = parse_category(row.get("category", ""))
    suitable_activities = parse_category(row.get("tag_category", ""))

    # --- Amenities ---
    about_dict = parse_about(row.get("about", ""))
    amenities = extract_amenities(about_dict)

    # --- Data sources ---
    import json
    data_sources: dict = {
        "google_maps_url": row.get("link", ""),
        "google_place_id": row.get("place_id", "") or row.get("data_id", ""),
        "input_id":        row.get("input_id", ""),
        "phone":           row.get("phone", ""),
        "price_range":     row.get("price_range", ""),
        "website":         row.get("website", ""),
    }
    if about_dict:
        data_sources["about"] = about_dict
        
    reviews_raw = row.get("user_reviews") or ""
    if reviews_raw:
        try:
            data_sources["user_reviews"] = json.loads(reviews_raw)
        except Exception:
            pass
            
    # Bỏ các key trống
    data_sources = {k: v for k, v in data_sources.items() if v}

    return Venue(
        name=name,
        name_en=name_en,
        city=city,
        district=district or None,
        address=address,
        latitude=lat,
        longitude=lng,
        avg_rating=avg_rating,
        price_per_person=price_per_person,
        review_count=0,
        venue_types=venue_types,
        amenities=amenities,
        suitable_activities=suitable_activities,
        image_urls=all_images,
        data_sources=data_sources,
        data_quality_score=0.6,
        last_scraped_at=datetime.now(timezone.utc),
        is_partner=False,
    )


# ─── Main ─────────────────────────────────────────────────────────────────────

async def main():
    # Kiểm tra file tồn tại
    missing = [f for f in CSV_FILES if not (DATA_DIR / f).exists()]
    if missing:
        print(f"[WARN] Không tìm thấy các file sau (sẽ bỏ qua): {missing}")

    async with AsyncSessionLocal() as db:

        # ── Bước 1: Xóa toàn bộ records cũ ──────────────────────────────────
        print("Đang xóa toàn bộ records cũ trong bảng venues...")
        # CASCADE để reset các bảng tham chiếu khoá ngoại (proposal_venues, user_favorites, ...)
        await db.execute(text("TRUNCATE TABLE venues RESTART IDENTITY CASCADE"))
        await db.commit()
        print("Đã xóa xong.\n")

        total_imported = 0
        total_skipped  = 0

        # ── Bước 2: Import từng file CSV ─────────────────────────────────────
        for filename, city_default in CSV_FILES.items():
            csv_path = DATA_DIR / filename
            if not csv_path.exists():
                print(f"[SKIP] Không tìm thấy: {csv_path}\n")
                continue

            print(f"{'='*55}")
            print(f"Import: {filename}  →  city: {city_default}")
            print(f"{'='*55}")

            batch: list[Venue] = []
            file_count   = 0
            file_skipped = 0

            with open(csv_path, newline="", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    venue = build_venue(row, city_default)
                    if venue is None:
                        file_skipped += 1
                        continue

                    batch.append(venue)
                    file_count += 1

                    if len(batch) >= BATCH_SIZE:
                        db.add_all(batch)
                        await db.commit()
                        print(f"  ✓ Đã commit {file_count} records...")
                        batch = []

            # Commit phần còn lại
            if batch:
                db.add_all(batch)
                await db.commit()

            print(f"[Done] {file_count} records imported, {file_skipped} bỏ qua.\n")
            total_imported += file_count
            total_skipped  += file_skipped

    print("=" * 55)
    print(f"[Hoàn thành] {total_imported} records đã được import vào bảng venues.")
    if total_skipped:
        print(f"             {total_skipped} records bỏ qua (thiếu tên).")
    print("=" * 55)


if __name__ == "__main__":
    asyncio.run(main())
