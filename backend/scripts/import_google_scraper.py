"""
Import Google Maps Scraper datasets (CSV + Coreclaw JSON) from MinIO into
PostgreSQL + Qdrant.

Sources:
    bondai-raw/raw/google-scraper/ho-chi-minh/ho-chi-minh.csv
    bondai-raw/raw/google-scraper/nha-trang/nha-trang.csv
    bondai-raw/raw/google-scraper/nha-trang/nha-trang.json   (Coreclaw format)
    bondai-raw/raw/google-scraper/vung-tau/*.csv
    bondai-raw/raw/google-scraper/binh-thuan/*.csv

Usage:
    cd backend
    venv\\Scripts\\python scripts\\import_google_scraper.py --dry-run
    venv\\Scripts\\python scripts\\import_google_scraper.py --city nha-trang
    venv\\Scripts\\python scripts\\import_google_scraper.py --city all
    venv\\Scripts\\python scripts\\import_google_scraper.py --city ho-chi-minh --limit 200

Notes:
    - Images: Google CDN URLs stored as-is (fast). Use migrate_venue_images.py
      later to re-upload them into MinIO images/google/{venue_id}/.
    - Venues with NO images automatically receive a category fallback URL from
      bondai-venues/images/fallbacks/{category}.jpg.
    - Dedup: Uses google_place_id as the unique key. Existing venues are skipped.
    - Embeddings: Queued via Celery → Qdrant after DB save.
    - minio package required: pip install minio
"""

import argparse
import asyncio
import csv
import io
import json
import re
import sys
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parents[1]  # backend/
sys.path.insert(0, str(ROOT))

try:
    from minio import Minio
except ImportError:
    print("Missing dependency. Run: pip install minio")
    sys.exit(1)

from app.core.config import get_settings
from app.db.session import AsyncSessionLocal
from app.services.scraper.venue_scraper import (
    save_venues_to_db,
    _apply_category_fallbacks,
    _compute_data_quality_score,
)
from app.services.storage import get_fallback_url

settings = get_settings()

# ─── MinIO config ─────────────────────────────────────────────────────────────
MINIO_ENDPOINT = "localhost:9000"
MINIO_ACCESS   = "bondai"
MINIO_SECRET   = "bondai_secret"
MINIO_BUCKET   = "bondai-raw"

# ─── City slug → canonical DB name ───────────────────────────────────────────
CITY_SLUG_MAP: dict[str, str] = {
    "ho-chi-minh":  "Ho Chi Minh City",
    "nha-trang":    "Nha Trang",
    "vung-tau":     "Vung Tau",
    "binh-thuan":   "Phan Thiet",
    "da-nang":      "Da Nang",
    "hanoi":        "Hanoi",
    "da-lat":       "Da Lat",
}

# ─── MinIO object paths per city slug ────────────────────────────────────────
# Each entry is a list of (object_name, format) tuples.
# format = "csv" | "coreclaw_json"
CITY_SOURCES: dict[str, list[tuple[str, str]]] = {
    "ho-chi-minh": [
        ("raw/google-scraper/ho-chi-minh/ho-chi-minh.csv", "csv"),
    ],
    "nha-trang": [
        ("raw/google-scraper/nha-trang/nha-trang.csv",  "csv"),
        ("raw/google-scraper/nha-trang/nha-trang.json", "coreclaw_json"),
    ],
    "vung-tau": [
        ("raw/google-scraper/vung-tau/vung-tau-ba-ria.csv", "csv"),
    ],
    "binh-thuan": [
        ("raw/google-scraper/binh-thuan/binh-thuan.csv",   "csv"),
        ("raw/google-scraper/binh-thuan/binh-thuan-1.csv", "csv"),
        ("raw/google-scraper/binh-thuan/binh-thuan-2.csv", "csv"),
        ("raw/google-scraper/binh-thuan/binh-thuan-3.csv", "csv"),
    ],
}

# ─── Google / general category → venue_type mapping ─────────────────────────
CATEGORY_MAP: dict[str, str] = {
    # Restaurants
    "restaurant": "restaurant",
    "seafood restaurant": "restaurant",
    "fine dining restaurant": "restaurant",
    "asian restaurant": "restaurant",
    "vietnamese restaurant": "restaurant",
    "korean restaurant": "restaurant",
    "japanese restaurant": "restaurant",
    "chinese restaurant": "restaurant",
    "italian restaurant": "restaurant",
    "barbecue restaurant": "restaurant",
    "hot pot restaurant": "restaurant",
    "vegetarian restaurant": "restaurant",
    "fast food restaurant": "restaurant",
    "nhà hàng": "restaurant",
    "nhà hàng hải sản": "restaurant",
    "nhà hàng việt nam": "restaurant",
    # Cafes / Desserts / Bakeries
    "cafe": "cafe",
    "coffee shop": "cafe",
    "bakery": "cafe",
    "pastry shop": "cafe",
    "ice cream shop": "cafe",
    "bubble tea shop": "cafe",
    "dessert shop": "cafe",
    "juice bar": "cafe",
    "smoothie shop": "cafe",
    "tea house": "cafe",
    "quán cà phê": "cafe",
    "quán trà": "cafe",
    "quán ăn": "cafe",
    # Bars / Nightlife
    "bar": "bar",
    "pub": "bar",
    "night club": "bar",
    "beer garden": "bar",
    "lounge": "bar",
    "quán bar": "bar",
    # Hotels / Accommodation
    "hotel": "hotel",
    "motel": "hotel",
    "guest house": "hotel",
    "hostel": "hotel",
    "serviced apartment": "hotel",
    "khách sạn": "hotel",
    # Resorts / Villas
    "resort": "resort",
    "villa": "resort",
    "bungalow": "resort",
    "khu nghỉ dưỡng": "resort",
    # Homestays
    "homestay": "homestay",
    "bed and breakfast": "homestay",
    # Karaoke
    "karaoke bar": "karaoke",
    "karaoke": "karaoke",
    # Entertainment
    "amusement park": "entertainment",
    "entertainment center": "entertainment",
    "shopping mall": "entertainment",
    "movie theater": "entertainment",
    "cinema": "entertainment",
    "museum": "entertainment",
    "art gallery": "entertainment",
    "aquarium": "entertainment",
    "night market": "entertainment",
    "billiards hall": "entertainment",
    "pool hall": "entertainment",
    "bowling alley": "entertainment",
    "trung tâm mua sắm": "entertainment",
    "bảo tàng": "entertainment",
    "rạp chiếu phim": "entertainment",
    # Spa / Wellness
    "spa": "spa",
    "massage therapist": "spa",
    "nail salon": "spa",
    "beauty salon": "spa",
    "spa & massage": "spa",
    # Street food
    "street food restaurant": "street_food",
    "food stall": "street_food",
    "snack bar": "street_food",
    "quán ăn vỉa hè": "street_food",
    # Outdoor / Attractions
    "beach": "outdoor",
    "park": "outdoor",
    "tourist attraction": "outdoor",
    "nature reserve": "outdoor",
    "bãi biển": "outdoor",
    "công viên": "outdoor",
    # Travel
    "travel agency": "travel",
    "car rental agency": "travel",
    "tour operator": "travel",
    # Heritage
    "heritage museum": "entertainment",
    "historical landmark": "outdoor",
    "temple": "outdoor",
    "church": "outdoor",
}


def _map_category(raw_category: str) -> list[str]:
    """Map a raw Google Maps category string to BondAI venue_types."""
    if not raw_category:
        return ["restaurant"]
    key = raw_category.strip().lower()
    if key in CATEGORY_MAP:
        return [CATEGORY_MAP[key]]
    # Partial match: check if any known key is contained in category
    for k, v in CATEGORY_MAP.items():
        if k in key or key in k:
            return [v]
    return ["restaurant"]  # default


def _parse_price(price_str: str) -> float | None:
    """
    Parse Google's price_range string to VND per person.
    Examples: '₫1,000,000+' → 1000000,  '₫50,000–₫200,000' → 125000 (midpoint)
    """
    if not price_str or price_str.strip() == "":
        return None
    # Remove currency symbol and spaces
    cleaned = re.sub(r"[₫\s]", "", price_str)
    # Range: e.g. "50,000-200,000"
    range_match = re.search(r"([\d,]+)[–\-]([\d,]+)", cleaned)
    if range_match:
        lo = int(range_match.group(1).replace(",", ""))
        hi = int(range_match.group(2).replace(",", ""))
        return float((lo + hi) // 2)
    # Single value with +: e.g. "1,000,000+"
    single_match = re.search(r"([\d,]+)\+?", cleaned)
    if single_match:
        return float(single_match.group(1).replace(",", ""))
    return None


def _extract_images_csv(images_json_str: str, thumbnail: str) -> list[str]:
    """
    Extract image URLs from the CSV 'images' column (JSON string).
    Falls back to thumbnail if images is empty.
    """
    urls: list[str] = []
    if images_json_str and images_json_str.strip() not in ("", "null", "[]"):
        try:
            imgs = json.loads(images_json_str)
            if isinstance(imgs, list):
                for item in imgs:
                    if isinstance(item, dict):
                        url = item.get("image") or item.get("url") or ""
                    else:
                        url = str(item)
                    if url and url.startswith("http"):
                        urls.append(url)
        except (json.JSONDecodeError, TypeError):
            pass
    if not urls and thumbnail and thumbnail.startswith("http"):
        urls.append(thumbnail)
    return urls[:8]  # cap at 8 images


def _extract_amenities_csv(about_json_str: str) -> list[str]:
    """
    Extract amenity/service tags from the 'about' column.
    Format: [{"id": "service_options", "name": "Service options", "options": [{"name": "Dine-in", "enabled": true}]}]
    """
    amenities: list[str] = []
    AMENITY_KEYWORDS = {
        "pool", "swimming pool", "wifi", "wi-fi", "free wifi",
        "parking", "free parking", "projector", "karaoke",
        "air conditioning", "garden", "rooftop", "sea view",
        "meeting room", "conference", "breakfast",
    }
    if not about_json_str or about_json_str.strip() in ("", "null", "[]"):
        return amenities
    try:
        about = json.loads(about_json_str)
        if isinstance(about, list):
            for section in about:
                for opt in section.get("options", []):
                    if opt.get("enabled"):
                        name = opt.get("name", "").lower()
                        if any(kw in name for kw in AMENITY_KEYWORDS):
                            amenities.append(opt["name"])
    except (json.JSONDecodeError, TypeError):
        pass
    return amenities


def _infer_activities(venue_types: list[str]) -> list[str]:
    """Infer suitable_activities from venue_types."""
    ACTIVITY_MAP = {
        "restaurant": ["team_dinner", "gala_dinner"],
        "resort": ["teambuilding", "offsite", "gala_dinner", "retreat"],
        "hotel": ["conference", "offsite", "gala_dinner"],
        "outdoor": ["teambuilding", "outdoor_activities"],
        "entertainment": ["teambuilding", "team_outing"],
        "cafe": ["workshop", "casual_meeting"],
        "bar": ["team_drinks", "networking"],
        "karaoke": ["team_entertainment"],
        "spa": ["wellness", "retreat"],
        "homestay": ["retreat", "offsite"],
        "street_food": ["team_outing"],
    }
    activities: set[str] = set()
    for vt in venue_types:
        for act in ACTIVITY_MAP.get(vt, []):
            activities.add(act)
    return list(activities)


# ─── CSV parser (Google Maps Scraper format) ──────────────────────────────────

def _parse_csv_row(row: dict, city: str) -> dict | None:
    """Transform one CSV row into a venue dict compatible with save_venues_to_db."""
    name = (row.get("title") or "").strip()
    if not name:
        return None
    name_en = (row.get("title_en") or "").strip() or None

    # City from complete_address JSON (more reliable than the input city)
    resolved_city = city
    place_id = (row.get("place_id") or "").strip()
    district: str | None = None
    try:
        ca_raw = row.get("complete_address") or "{}"
        ca = json.loads(ca_raw) if isinstance(ca_raw, str) else ca_raw
        if isinstance(ca, dict):
            # "city" field in complete_address is usually "Ho Chi Minh" etc.
            district = ca.get("borough") or ca.get("neighborhood") or None
    except (json.JSONDecodeError, TypeError):
        pass

    lat_str  = row.get("latitude")  or ""
    lon_str  = row.get("longitude") or ""
    lat  = float(lat_str)  if lat_str  else None
    lon  = float(lon_str)  if lon_str  else None

    rating_str = row.get("review_rating") or ""
    rating = float(rating_str) if rating_str else None

    count_str = row.get("review_count") or ""
    review_count = int(float(count_str)) if count_str else 0

    price = _parse_price(row.get("price_range") or "")

    category = row.get("category") or ""
    venue_types = _map_category(category)
    activities  = _infer_activities(venue_types)

    images   = _extract_images_csv(row.get("images") or "", row.get("thumbnail") or "")
    amenities = _extract_amenities_csv(row.get("about") or "")

    data_sources: dict = {"google_place_id": place_id} if place_id else {}
    if row.get("website"):
        data_sources["website"] = row["website"]
    if row.get("phone"):
        data_sources["phone"] = row["phone"]
    cid = row.get("cid") or ""
    if cid:
        data_sources["google_cid"] = cid
    data_sources["source"] = "google_maps_csv"

    return {
        "name":                name,
        "name_en":             name_en,
        "city":                resolved_city,
        "district":            district,
        "address":             (row.get("address") or "").strip(),
        "latitude":            lat,
        "longitude":           lon,
        "avg_rating":          rating,
        "review_count":        review_count,
        "price_per_person":    price,
        "venue_types":         venue_types,
        "amenities":           amenities,
        "suitable_activities": activities,
        "image_urls":          images,
        "data_sources":        data_sources,
    }


def _iter_csv_rows(data: bytes, city: str) -> Iterator[dict]:
    """Yield raw venue dicts from a CSV bytes object."""
    text = data.decode("utf-8-sig")  # strip BOM if present
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        venue = _parse_csv_row(row, city)
        if venue:
            yield venue


# ─── Coreclaw JSON parser (flattened key format) ──────────────────────────────

def _parse_coreclaw_record(rec: dict, city: str) -> dict | None:
    """
    Transform a Coreclaw JSON record into a venue dict.
    Coreclaw uses flattened notation: rec['images/0/image'], rec['images/1/image'], etc.
    """
    name = (rec.get("title") or "").strip()
    if not name:
        return None

    lat_str = str(rec.get("latitude") or "")
    lon_str = str(rec.get("longitude") or "")
    lat = float(lat_str) if lat_str else None
    lon = float(lon_str) if lon_str else None

    rating_str = str(rec.get("review_rating") or "")
    rating = float(rating_str) if rating_str else None

    count_str = str(rec.get("review_count") or "0")
    review_count = int(float(count_str)) if count_str else 0

    price = _parse_price(str(rec.get("price_range") or ""))

    category = str(rec.get("primary_category") or rec.get("category") or "")
    venue_types = _map_category(category)
    activities  = _infer_activities(venue_types)

    # Extract images from flattened keys: images/0/image, images/1/image, ...
    images: list[str] = []
    i = 0
    while True:
        url = rec.get(f"images/{i}/image") or ""
        if not url:
            break
        if url.startswith("http"):
            images.append(url)
        i += 1
        if i > 20:
            break
    if not images:
        thumb = rec.get("thumbnail") or ""
        if thumb.startswith("http"):
            images.append(thumb)

    # Address: 'address' field is usually full
    address = (rec.get("address") or "").strip()
    # District: 'state' field is like "Nha Trang, Khánh Hòa" → first part
    state_raw = rec.get("state") or ""
    district: str | None = None
    if state_raw and "," in state_raw:
        district = state_raw.split(",")[0].strip()

    data_id  = rec.get("data_id") or rec.get("cid") or ""
    place_url = rec.get("url") or ""

    data_sources: dict = {}
    if data_id:
        data_sources["google_place_id"] = data_id
    if place_url:
        data_sources["google_url"] = place_url[:200]
    if rec.get("website"):
        data_sources["website"] = rec["website"]
    if rec.get("phone"):
        data_sources["phone"] = rec["phone"]
    if rec.get("facebook_url_1"):
        data_sources["facebook"] = rec["facebook_url_1"]
    data_sources["source"] = "coreclaw_json"

    return {
        "name":                name,
        "city":                city,
        "district":            district,
        "address":             address,
        "latitude":            lat,
        "longitude":           lon,
        "avg_rating":          rating,
        "review_count":        review_count,
        "price_per_person":    price,
        "venue_types":         venue_types,
        "amenities":           [],
        "suitable_activities": activities,
        "image_urls":          images[:8],
        "data_sources":        data_sources,
    }


def _iter_coreclaw_json(data: bytes, city: str) -> Iterator[dict]:
    """Yield raw venue dicts from Coreclaw JSON bytes."""
    records = json.loads(data.decode("utf-8"))
    if isinstance(records, dict):
        # Might be wrapped: {"data": [...]}
        for v in records.values():
            if isinstance(v, list):
                records = v
                break
        else:
            records = [records]
    for rec in records:
        venue = _parse_coreclaw_record(rec, city)
        if venue:
            yield venue


# ─── Dedup helper ─────────────────────────────────────────────────────────────

def _dedup(venues: list[dict]) -> list[dict]:
    """Remove duplicate venues by google_place_id within the same batch."""
    seen_place_ids: set[str] = set()
    seen_name_city: set[tuple[str, str]] = set()
    result: list[dict] = []
    for v in venues:
        pid = v.get("data_sources", {}).get("google_place_id") or ""
        key_nc = (v["name"].lower(), v["city"])
        if pid and pid in seen_place_ids:
            continue
        if key_nc in seen_name_city:
            continue
        if pid:
            seen_place_ids.add(pid)
        seen_name_city.add(key_nc)
        result.append(v)
    return result


# ─── Main import logic ────────────────────────────────────────────────────────

def _list_available_objects(client: "Minio", city_slug: str) -> list[str]:
    """List all objects in MinIO matching this city's prefix."""
    prefix = f"raw/google-scraper/{city_slug}/"
    try:
        objs = list(client.list_objects(MINIO_BUCKET, prefix=prefix, recursive=True))
        return [o.object_name for o in objs]
    except Exception as e:
        print(f"  [WARN] Could not list objects for prefix {prefix}: {e}")
        return []


def _read_minio_object(client: "Minio", obj_name: str) -> bytes | None:
    """Download an object from MinIO and return its bytes."""
    try:
        response = client.get_object(MINIO_BUCKET, obj_name)
        data = response.read()
        response.close()
        return data
    except Exception as e:
        print(f"  [ERROR] Cannot read {obj_name}: {e}")
        return None


async def import_city(
    city_slug: str,
    client: "Minio",
    limit: int = 0,
    dry_run: bool = False,
) -> int:
    """Import all sources for one city slug. Returns number of venues saved."""
    canonical_city = CITY_SLUG_MAP.get(city_slug)
    if not canonical_city:
        print(f"[SKIP] Unknown city slug: {city_slug}")
        return 0

    sources = CITY_SOURCES.get(city_slug)
    if not sources:
        # Auto-discover CSVs under the prefix
        available = _list_available_objects(client, city_slug)
        sources = [
            (obj, "csv" if obj.endswith(".csv") else "coreclaw_json")
            for obj in available
            if obj.endswith(".csv") or obj.endswith(".json")
        ]
        if not sources:
            print(f"[SKIP] No files found for city: {city_slug}")
            return 0

    all_venues: list[dict] = []

    for obj_name, fmt in sources:
        print(f"\n  Reading {obj_name}  (format: {fmt})...")
        data = _read_minio_object(client, obj_name)
        if data is None:
            continue

        count_before = len(all_venues)
        try:
            if fmt == "csv":
                for v in _iter_csv_rows(data, canonical_city):
                    all_venues.append(v)
            elif fmt == "coreclaw_json":
                for v in _iter_coreclaw_json(data, canonical_city):
                    all_venues.append(v)
        except Exception as e:
            print(f"  [ERROR] Failed to parse {obj_name}: {e}")
            continue
        count_after = len(all_venues)
        print(f"  Parsed {count_after - count_before} records from {obj_name}")

    if not all_venues:
        print(f"[{city_slug}] No venues parsed.")
        return 0

    # Dedup within this batch
    before_dedup = len(all_venues)
    all_venues = _dedup(all_venues)
    print(f"\n  Dedup: {before_dedup} → {len(all_venues)} unique venues")

    # Apply limit
    if limit > 0 and len(all_venues) > limit:
        all_venues = all_venues[:limit]
        print(f"  Limit applied: keeping first {limit}")

    # Apply category fallbacks (fills missing ratings / prices)
    _apply_category_fallbacks(all_venues)

    # Assign fallback images for venues with no images at all
    no_img_count = 0
    for v in all_venues:
        if not v.get("image_urls"):
            v["image_urls"] = [get_fallback_url(v.get("venue_types", []))]
            no_img_count += 1
    if no_img_count:
        print(f"  Fallback images assigned to {no_img_count} image-less venues")

    # Compute data quality scores
    for v in all_venues:
        v["data_quality_score"] = _compute_data_quality_score(v)

    avg_quality = sum(v["data_quality_score"] for v in all_venues) / len(all_venues)
    has_images  = sum(1 for v in all_venues if v.get("image_urls"))
    has_rating  = sum(1 for v in all_venues if v.get("avg_rating"))
    has_lat     = sum(1 for v in all_venues if v.get("latitude"))

    print(f"\n  === {canonical_city} ({len(all_venues)} venues) ===")
    print(f"  Has images  : {has_images}/{len(all_venues)}")
    print(f"  Has rating  : {has_rating}/{len(all_venues)}")
    print(f"  Has lat/lon : {has_lat}/{len(all_venues)}")
    print(f"  Avg quality : {avg_quality:.2f}")

    if dry_run:
        print("  [DRY RUN] Skipping DB save.")
        # Print a couple samples
        for i, v in enumerate(all_venues[:3]):
            print(f"\n  Sample {i+1}: {v['name']} | {v['city']} | types={v['venue_types']} | rating={v['avg_rating']} | images={len(v['image_urls'])}")
        return 0

    # Save to PostgreSQL (+ queue Celery embedding tasks)
    async with AsyncSessionLocal() as db:
        saved = await save_venues_to_db(all_venues, db)

    print(f"  Saved {saved}/{len(all_venues)} venues to PostgreSQL (embeddings queued)")
    return saved


async def import_local_city(
    city_slug: str,
    local_dir: str,
    limit: int = 0,
    dry_run: bool = False,
) -> int:
    """Import sources for one city slug from a local directory."""
    canonical_city = CITY_SLUG_MAP.get(city_slug)
    if not canonical_city:
        print(f"[SKIP] Unknown city slug: {city_slug}")
        return 0

    local_path = Path(local_dir)
    if not local_path.exists():
        print(f"[SKIP] Local dir not found: {local_dir}")
        return 0

    # Determine filename mapping
    file_map = {
        "ho-chi-minh": "ho-chi-minh.csv",
        "da-nang": "da-nang.csv",
        "vung-tau": "ba-ria-vung-tau.csv",
    }
    
    filename = file_map.get(city_slug, f"{city_slug}.csv")
    filepath = local_path / filename

    if not filepath.exists():
        print(f"[SKIP] File not found: {filepath}")
        return 0

    print(f"\n  Reading {filepath}  (format: csv)...")
    with open(filepath, "rb") as f:
        data = f.read()

    all_venues: list[dict] = []
    try:
        for v in _iter_csv_rows(data, canonical_city):
            all_venues.append(v)
    except Exception as e:
        print(f"  [ERROR] Failed to parse {filepath}: {e}")
        return 0
        
    print(f"  Parsed {len(all_venues)} records from {filename}")

    if not all_venues:
        print(f"[{city_slug}] No venues parsed.")
        return 0

    # Dedup within this batch
    before_dedup = len(all_venues)
    all_venues = _dedup(all_venues)
    print(f"\n  Dedup: {before_dedup} → {len(all_venues)} unique venues")

    # Apply limit
    if limit > 0 and len(all_venues) > limit:
        all_venues = all_venues[:limit]
        print(f"  Limit applied: keeping first {limit}")

    # Apply category fallbacks
    _apply_category_fallbacks(all_venues)

    # Assign fallback images
    no_img_count = 0
    for v in all_venues:
        if not v.get("image_urls"):
            v["image_urls"] = [get_fallback_url(v.get("venue_types", []))]
            no_img_count += 1
    if no_img_count:
        print(f"  Fallback images assigned to {no_img_count} image-less venues")

    # Compute data quality scores
    for v in all_venues:
        v["data_quality_score"] = _compute_data_quality_score(v)

    avg_quality = sum(v["data_quality_score"] for v in all_venues) / len(all_venues)
    has_images  = sum(1 for v in all_venues if v.get("image_urls"))
    has_rating  = sum(1 for v in all_venues if v.get("avg_rating"))
    has_lat     = sum(1 for v in all_venues if v.get("latitude"))

    print(f"\n  === {canonical_city} ({len(all_venues)} venues) ===")
    print(f"  Has images  : {has_images}/{len(all_venues)}")
    print(f"  Has rating  : {has_rating}/{len(all_venues)}")
    print(f"  Has lat/lon : {has_lat}/{len(all_venues)}")
    print(f"  Avg quality : {avg_quality:.2f}")

    if dry_run:
        print("  [DRY RUN] Skipping DB save.")
        return 0

    # Save to PostgreSQL
    async with AsyncSessionLocal() as db:
        saved = await save_venues_to_db(all_venues, db)

    print(f"  Saved {saved}/{len(all_venues)} venues to PostgreSQL (embeddings queued)")
    return saved


async def main():
    parser = argparse.ArgumentParser(
        description="Import Google Maps Scraper datasets from MinIO into PostgreSQL + Qdrant"
    )
    parser.add_argument(
        "--city",
        default="all",
        help=(
            "City slug to import: ho-chi-minh | nha-trang | vung-tau | binh-thuan | all. "
            "Default: all"
        ),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Max venues per city (0 = no limit). Useful for test runs.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse and show stats without writing to DB.",
    )
    parser.add_argument(
        "--local-dir",
        type=str,
        default="",
        help="Path to local directory containing CSV files (e.g. ../data). If provided, will read from local instead of MinIO.",
    )
    args = parser.parse_args()

    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except AttributeError:
            pass

    client = Minio(MINIO_ENDPOINT, access_key=MINIO_ACCESS, secret_key=MINIO_SECRET, secure=False)

    # Which cities to process
    if args.city == "all":
        city_slugs = list(CITY_SOURCES.keys())
    else:
        city_slugs = [args.city]

    total_saved = 0
    for slug in city_slugs:
        print(f"\n{'='*60}")
        print(f"CITY: {slug} ({CITY_SLUG_MAP.get(slug, '?')})")
        print("=" * 60)
        if args.local_dir:
            saved = await import_local_city(
                city_slug=slug,
                local_dir=args.local_dir,
                limit=args.limit,
                dry_run=args.dry_run,
            )
        else:
            saved = await import_city(
                city_slug=slug,
                client=client,
                limit=args.limit,
                dry_run=args.dry_run,
            )
        total_saved += saved

    print(f"\n{'='*60}")
    print(f"DONE. Total venues saved: {total_saved}")
    print("=" * 60)
    if not args.dry_run and total_saved > 0:
        print("\nNext step: sync embeddings to Qdrant:")
        print("  venv\\Scripts\\python scripts\\sync_qdrant.py")


if __name__ == "__main__":
    asyncio.run(main())
