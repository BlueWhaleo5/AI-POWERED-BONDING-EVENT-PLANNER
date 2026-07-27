"""
Sync all venues from PostgreSQL → Qdrant (create embeddings).

Usage:
    cd backend
    python scripts/sync_qdrant.py                   # sync all venues (skip existing)
    python scripts/sync_qdrant.py --city "Vung Tau" # sync one city
    python scripts/sync_qdrant.py --dry-run         # preview only, no upsert
    python scripts/sync_qdrant.py --clear           # xóa collection cũ rồi sync lại toàn bộ
    python scripts/sync_qdrant.py --clear --city "Ho Chi Minh City"  # clear + sync 1 thành phố

What it does:
  1. [--clear] Xóa collection Qdrant cũ và tạo lại (nên dùng sau replace_venues_from_csv.py)
  2. Reads all (or filtered) venues from PostgreSQL
  3. Builds a rich text description per venue
  4. Embeds via Gemini gemini-embedding-001 (FREE)
  5. Upserts the vector + payload into Qdrant

Rate limits:
  Gemini embedding-001: 1500 req/min on free tier — we add a small delay
  per batch to stay safely within limits.
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path


class DailyQuotaExceeded(Exception):
    """Raised when the Gemini free-tier daily quota is exhausted."""
    pass

ROOT = Path(__file__).resolve().parents[1]  # backend/
sys.path.insert(0, str(ROOT))

import google.generativeai as genai
from sqlalchemy import select
from qdrant_client.models import GeoPoint

from app.core.config import get_settings
from app.db.session import AsyncSessionLocal
from app.db.qdrant import get_qdrant_client, ensure_collection, ensure_shard_key, _known_shard_keys
from app.models.models import Venue

settings = get_settings()
genai.configure(api_key=settings.GOOGLE_API_KEY)

BATCH_SIZE = 20          # venues per batch
BATCH_DELAY_SEC = 12.0  # 5 batches/min × 20 venues = 100 req/min (free tier limit)
MAX_RETRIES = 4         # retry on 429 with exponential back-off


def _build_description(venue: Venue) -> str:
    """Build rich text description for embedding."""
    # Include English name so the embedding covers both VI and EN search queries.
    name_str = venue.name
    if venue.name_en:
        name_str += f" ({venue.name_en})"
    parts = [
        f"{name_str} tại {venue.district or ''} {venue.city}.",
        f"Sức chứa {venue.capacity_min}–{venue.capacity_max} người.",
    ]
    if venue.venue_types:
        parts.append(f"Loại hình: {', '.join(venue.venue_types)}.")
    if venue.amenities:
        parts.append(f"Tiện ích: {', '.join(venue.amenities)}.")
    if venue.suitable_activities:
        parts.append(f"Phù hợp cho: {', '.join(venue.suitable_activities)}.")
    if venue.price_per_person:
        parts.append(f"Giá: {venue.price_per_person:,.0f} VNĐ/người.")
    if venue.avg_rating:
        parts.append(f"Đánh giá: {venue.avg_rating}/5.")
    if venue.address:
        parts.append(f"Địa chỉ: {venue.address}.")
    return " ".join(parts)


def _embed_batch(texts: list[str]) -> list[list[float]]:
    """Embed multiple texts using Gemini, with retry on per-minute 429.

    Raises DailyQuotaExceeded if the free-tier daily cap is hit so the
    caller can exit gracefully and resume tomorrow.
    """
    import time, re
    for attempt in range(MAX_RETRIES):
        try:
            result = genai.embed_content(
                model=settings.EMBEDDING_MODEL,
                content=texts,
                task_type="retrieval_document",
            )
            return result["embedding"]
        except Exception as e:
            err_str = str(e)
            if "429" in err_str or "quota" in err_str.lower():
                # Detect DAILY quota (quota_id contains 'PerDay')
                if "PerDay" in err_str or "per_day" in err_str.lower():
                    raise DailyQuotaExceeded(
                        "Gemini free-tier daily quota (1,000 req/day) exhausted. "
                        "Re-run this script tomorrow — it will resume from where it left off."
                    )
                # Per-minute rate limit → retry with back-off
                delay = 65  # default: wait 65s to reset 1-min window
                match = re.search(r"retry in (\d+)", err_str)
                if match:
                    delay = int(match.group(1)) + 5
                if attempt < MAX_RETRIES - 1:
                    print(f"\n  [RATE LIMIT] Waiting {delay}s before retry {attempt+2}/{MAX_RETRIES}...", flush=True)
                    time.sleep(delay)
                else:
                    raise
            else:
                raise
    raise RuntimeError("Max retries exceeded")


async def clear_collection() -> None:
    """Xóa và tạo lại collection Qdrant từ đầu (delete + recreate).

    Dùng delete_collection thay vì scroll+delete để xử lý đúng khi
    collection bị corrupt hoặc có schema cũ (e.g. custom sharding).
    """
    client = get_qdrant_client()
    settings_obj = get_settings()
    collection_name = settings_obj.QDRANT_COLLECTION_NAME

    existing = await client.get_collections()
    names = [c.name for c in existing.collections]

    if collection_name in names:
        print(f"[CLEAR] Đang xóa collection '{collection_name}'...")
        try:
            await client.delete_collection(collection_name)
            print(f"[CLEAR] ✓ Đã xóa collection '{collection_name}'.")
        except Exception as e:
            print(f"[CLEAR] ⚠️  delete_collection thất bại ({e}), thử scroll+delete...")
            # Fallback: scroll + delete từng batch
            deleted = 0
            offset = None
            while True:
                scroll_result, next_offset = await client.scroll(
                    collection_name=collection_name,
                    limit=1000,
                    offset=offset,
                    with_payload=False,
                    with_vectors=False,
                )
                if not scroll_result:
                    break
                ids = [p.id for p in scroll_result]
                await client.delete(collection_name=collection_name, points_selector=ids)
                deleted += len(ids)
                if next_offset is None:
                    break
                offset = next_offset
            print(f"[CLEAR] ✓ Fallback: đã xóa {deleted:,} points.")
    else:
        print(f"[CLEAR] Collection '{collection_name}' chưa tồn tại.")

    # Tạo lại collection sạch
    await ensure_collection()
    print(f"[CLEAR] ✓ Collection '{collection_name}' đã được tạo lại.\n")

    # Reset shard key cache
    _known_shard_keys.clear()



async def _get_all_existing_ids(client, collection_name: str) -> set[str]:
    """Scroll all existing point IDs from Qdrant with pagination."""
    existing_ids = set()
    offset = None
    while True:
        try:
            scroll_res, next_offset = await client.scroll(
                collection_name=collection_name,
                limit=1000,
                offset=offset,
                with_payload=False,
                with_vectors=False,
            )
            for point in scroll_res:
                existing_ids.add(str(point.id))
            if next_offset is None or not scroll_res:
                break
            offset = next_offset
        except Exception as e:
            print(f"⚠️ Error fetching existing points from Qdrant: {e}")
            break
    return existing_ids



async def sync_venues(city_filter: str | None = None, dry_run: bool = False, clear: bool = False):
    client = get_qdrant_client()

    # Xóa và tạo lại collection nếu --clear
    if clear:
        await clear_collection()
    else:
        await ensure_collection()

    existing_ids = set()
    if not clear:
        print("🔍 Retrieving existing points from Qdrant to save API quota...")
        existing_ids = await _get_all_existing_ids(client, settings.QDRANT_COLLECTION_NAME)

    async with AsyncSessionLocal() as db:
        # Chỉ lấy id và city của các venues để kiểm tra & lọc nhẹ nhàng trước, tránh kéo 46k+ venues cùng lúc gây quá tải/crash connection.
        stmt = select(Venue.id, Venue.city)
        if city_filter:
            stmt = stmt.where(Venue.city == city_filter)
        result = await db.execute(stmt)
        all_venues_meta = result.all()

    if not all_venues_meta:
        print(f"❌ No venues found{' for city: ' + city_filter if city_filter else ''}.")
        return

    total_in_db = len(all_venues_meta)
    if not clear:
        to_sync = [row for row in all_venues_meta if str(row.id) not in existing_ids]
    else:
        to_sync = list(all_venues_meta)

    if not to_sync:
        print(f"✅ All {total_in_db} venues{' for city: ' + city_filter if city_filter else ''} are already synced!")
        return

    total = len(to_sync)
    cities = sorted({row.city for row in to_sync})
    print(f"\n{'='*60}")
    print(f"Total in DB   : {total_in_db}")
    print(f"Already synced: {len(existing_ids)}")
    print(f"To be synced  : {total}")
    print(f"Cities        : {', '.join(cities)}")
    print(f"Batch size    : {BATCH_SIZE}")
    print(f"Dry run       : {dry_run}")
    print(f"{'='*60}\n")

    if dry_run:
        print("[DRY RUN] No embeddings or upserts will be performed.")
        return

    # Ensure shard keys exist for all cities
    for city in cities:
        await ensure_shard_key(city)
        print(f"  ✅ Shard key ready: {city}")

    # Process in batches
    upserted = 0
    failed = 0
    t_start = time.time()

    for batch_start in range(0, total, BATCH_SIZE):
        batch_meta = to_sync[batch_start : batch_start + BATCH_SIZE]
        batch_ids = [row.id for row in batch_meta]

        # Query lấy chi tiết các venues trong batch này
        async with AsyncSessionLocal() as db:
            stmt_batch = select(Venue).where(Venue.id.in_(batch_ids))
            res_batch = await db.execute(stmt_batch)
            batch = res_batch.scalars().all()

        batch_num = batch_start // BATCH_SIZE + 1
        total_batches = (total + BATCH_SIZE - 1) // BATCH_SIZE

        print(f"[{batch_num}/{total_batches}] Embedding {len(batch)} venues...", end=" ", flush=True)

        # Build descriptions
        descriptions = [_build_description(v) for v in batch]

        try:
            vectors = _embed_batch(descriptions)
        except DailyQuotaExceeded as e:
            print(f"\n🛑 DAILY QUOTA EXHAUSTED: {e}")
            elapsed = time.time() - t_start
            print(f"\n{'='*60}")
            print(f"  Upserted so far : {upserted}/{total}")
            print(f"  Failed so far   : {failed}")
            print(f"  Time elapsed    : {elapsed:.1f}s")
            print(f"  Remaining       : {total - upserted - failed}")
            print(f"{'='*60}")
            print("💡 Re-run tomorrow: python scripts/sync_qdrant.py")
            print("   (Already-synced venues will be skipped automatically)")
            return
        except Exception as e:
            print(f"❌ Embedding failed: {e}")
            failed += len(batch)
            await asyncio.sleep(5)  # back off on error
            continue

        # Upsert each venue's vector into Qdrant
        points = []
        for venue, vector in zip(batch, vectors):
            payload = {
                "venue_id": str(venue.id),
                "name": venue.name,
                "name_en": venue.name_en,
                "city": venue.city,
                "district": venue.district,
                "address": venue.address,
                "capacity_min": venue.capacity_min,
                "capacity_max": venue.capacity_max,
                "price_per_person": venue.price_per_person,
                "venue_types": venue.venue_types or [],
                "amenities": venue.amenities or [],
                "suitable_activities": venue.suitable_activities or [],
                "avg_rating": venue.avg_rating,
                "review_count": venue.review_count,
                "image_urls": venue.image_urls or [],
                "is_partner": venue.is_partner,
                "liteapi_hotel_id": venue.liteapi_hotel_id,
                "data_quality_score": venue.data_quality_score,
            }
            if venue.latitude is not None and venue.longitude is not None:
                payload["geo"] = GeoPoint(lat=venue.latitude, lon=venue.longitude).model_dump()

            points.append({
                "id": str(venue.id),
                "vector": vector,
                "payload": payload,
            })

        # Upsert with retry on transient 500 errors
        upsert_ok = False
        for upsert_attempt in range(5):
            try:
                await client.upsert(
                    collection_name=settings.QDRANT_COLLECTION_NAME,
                    points=points,
                )
                upserted += len(batch)
                print(f"✅ ({upserted}/{total} done)")
                upsert_ok = True
                break
            except Exception as e:
                err_str = str(e)
                if upsert_attempt < 4:
                    delay = 5 * (2 ** upsert_attempt)  # 5, 10, 20, 40s
                    print(f"⚠️  Upsert attempt {upsert_attempt+1}/5 failed, retrying in {delay}s: {err_str[:120]}")
                    await asyncio.sleep(delay)
                else:
                    print(f"❌ Qdrant upsert failed after 5 attempts: {e}")
                    failed += len(batch)

        # Rate-limit delay between batches
        if batch_start + BATCH_SIZE < total:
            await asyncio.sleep(BATCH_DELAY_SEC)

    elapsed = time.time() - t_start
    print(f"\n{'='*60}")
    print(f"  Upserted : {upserted}/{total}")
    print(f"  Failed   : {failed}")
    print(f"  Time     : {elapsed:.1f}s")
    print(f"{'='*60}")
    print("✅ Qdrant sync complete! Semantic search is now live.")


async def main():
    parser = argparse.ArgumentParser(description="Sync PostgreSQL venues → Qdrant")
    parser.add_argument("--city", default=None, help="Filter to a single city (e.g. 'Vung Tau')")
    parser.add_argument("--dry-run", action="store_true", help="Preview only, no API calls")
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Xóa toàn bộ collection Qdrant cũ và tạo lại trước khi sync. "
             "Dùng sau khi chạy replace_venues_from_csv.py để đảm bảo Qdrant đồng bộ với Supabase.",
    )
    args = parser.parse_args()

    if args.clear and args.dry_run:
        print("[WARN] --clear bị bỏ qua khi dùng --dry-run.")
        args.clear = False

    await sync_venues(city_filter=args.city, dry_run=args.dry_run, clear=args.clear)


if __name__ == "__main__":
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    asyncio.run(main())
