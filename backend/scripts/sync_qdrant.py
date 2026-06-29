"""
Sync all venues from PostgreSQL → Qdrant (create embeddings).

Usage:
    cd backend
    python scripts/sync_qdrant.py              # sync all venues
    python scripts/sync_qdrant.py --city "Vung Tau"  # sync one city
    python scripts/sync_qdrant.py --dry-run    # preview only, no upsert

What it does:
  1. Reads all (or filtered) venues from PostgreSQL
  2. Builds a rich text description per venue
  3. Embeds via Gemini text-embedding-004 (FREE)
  4. Upserts the vector + payload into Qdrant

Rate limits:
  Gemini embedding-004: 1500 req/min on free tier — we add a small delay
  per batch to stay safely within limits.
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # backend/
sys.path.insert(0, str(ROOT))

import google.generativeai as genai
from sqlalchemy import select
from qdrant_client.models import GeoPoint

from app.core.config import get_settings
from app.db.session import AsyncSessionLocal
from app.db.qdrant import get_qdrant_client, ensure_collection, ensure_shard_key
from app.models.models import Venue

settings = get_settings()
genai.configure(api_key=settings.GOOGLE_API_KEY)

BATCH_SIZE = 20          # venues per batch
BATCH_DELAY_SEC = 12.0  # 5 batches/min × 20 venues = 100 req/min (free tier limit)
MAX_RETRIES = 4         # retry on 429 with exponential back-off


def _build_description(venue: Venue) -> str:
    """Build rich text description for embedding."""
    parts = [
        f"{venue.name} tại {venue.district or ''} {venue.city}.",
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
    """Embed multiple texts using Gemini, with retry on 429 rate limit."""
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
                # Try to parse retry_delay from error message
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


async def sync_venues(city_filter: str | None = None, dry_run: bool = False):
    client = get_qdrant_client()

    # Ensure collection exists
    await ensure_collection()

    async with AsyncSessionLocal() as db:
        stmt = select(Venue)
        if city_filter:
            stmt = stmt.where(Venue.city == city_filter)
        result = await db.execute(stmt)
        venues = result.scalars().all()

    if not venues:
        print(f"❌ No venues found{' for city: ' + city_filter if city_filter else ''}.")
        return

    total = len(venues)
    cities = sorted({v.city for v in venues})
    print(f"\n{'='*60}")
    print(f"Venues to sync: {total}")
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
        batch = venues[batch_start : batch_start + BATCH_SIZE]
        batch_num = batch_start // BATCH_SIZE + 1
        total_batches = (total + BATCH_SIZE - 1) // BATCH_SIZE

        # Check existing points in Qdrant to save API quota
        batch_ids = [str(v.id) for v in batch]
        try:
            existing_points = await client.retrieve(
                collection_name=settings.QDRANT_COLLECTION_NAME,
                ids=batch_ids,
                with_payload=False,
                with_vectors=False
            )
            existing_ids = {str(point.id) for point in existing_points}
        except Exception as e:
            print(f"⚠️ Warning: Failed to retrieve existing points (this might be a shard key issue or connection issue): {e}")
            existing_ids = set()

        missing_batch = [v for v in batch if str(v.id) not in existing_ids]
        
        if not missing_batch:
            print(f"[{batch_num}/{total_batches}] Skipping {len(batch)} venues (already embedded).")
            continue

        print(f"[{batch_num}/{total_batches}] Embedding {len(missing_batch)} new venues...", end=" ", flush=True)

        # Build descriptions
        descriptions = [_build_description(v) for v in missing_batch]

        try:
            vectors = _embed_batch(descriptions)
        except Exception as e:
            print(f"❌ Embedding failed: {e}")
            failed += len(missing_batch)
            await asyncio.sleep(5)  # back off on error
            continue

        # Upsert each venue's vector into Qdrant
        points = []
        for venue, vector in zip(missing_batch, vectors):
            payload = {
                "venue_id": str(venue.id),
                "name": venue.name,
                "city": venue.city,
                "district": venue.district,
                "capacity_min": venue.capacity_min,
                "capacity_max": venue.capacity_max,
                "price_per_person": venue.price_per_person,
                "venue_types": venue.venue_types or [],
                "amenities": venue.amenities or [],
                "avg_rating": venue.avg_rating,
                "data_quality_score": venue.data_quality_score,
            }
            if venue.latitude is not None and venue.longitude is not None:
                payload["geo"] = GeoPoint(lat=venue.latitude, lon=venue.longitude).model_dump()

            points.append({
                "id": str(venue.id),
                "vector": vector,
                "payload": payload,
            })

        try:
            # Group by city for shard-key routing
            by_city: dict[str, list] = {}
            for p, v in zip(points, missing_batch):
                by_city.setdefault(v.city, []).append(p)

            for city, city_points in by_city.items():
                await client.upsert(
                    collection_name=settings.QDRANT_COLLECTION_NAME,
                    points=city_points,
                    shard_key_selector=city,
                )
            upserted += len(batch)
            print(f"✅ ({upserted}/{total} done)")
        except Exception as e:
            print(f"❌ Qdrant upsert failed: {e}")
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
    args = parser.parse_args()

    await sync_venues(city_filter=args.city, dry_run=args.dry_run)


if __name__ == "__main__":
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    asyncio.run(main())
