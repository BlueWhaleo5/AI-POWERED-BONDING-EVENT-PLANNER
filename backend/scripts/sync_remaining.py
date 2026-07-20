"""Sync remaining (un-indexed) venues from PostgreSQL to Qdrant."""
import asyncio, sys, time, re
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, '.')

import google.generativeai as genai
from sqlalchemy import select
from qdrant_client.models import GeoPoint
from app.core.config import get_settings
from app.db.session import AsyncSessionLocal
from app.db.qdrant import get_qdrant_client, ensure_shard_key
from app.models.models import Venue

settings = get_settings()
genai.configure(api_key=settings.GOOGLE_API_KEY)


def embed_one(text: str) -> list[float] | None:
    for attempt in range(5):
        try:
            r = genai.embed_content(
                model=settings.EMBEDDING_MODEL,
                content=text,
                task_type="retrieval_document",
            )
            return r["embedding"]
        except Exception as e:
            err = str(e)
            if "429" in err or "quota" in err.lower():
                m = re.search(r"retry in (\d+)", err)
                wait = int(m.group(1)) + 5 if m else 65
                print(f"  [RATE LIMIT] Waiting {wait}s...", flush=True)
                time.sleep(wait)
            else:
                print(f"  ERROR: {e}", flush=True)
                return None
    return None


async def main():
    client = get_qdrant_client()

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Venue))
        all_venues = result.scalars().all()

    # Get IDs already indexed in Qdrant with pagination
    existing_ids = set()
    offset = None
    while True:
        try:
            scroll_res, next_offset = await client.scroll(
                collection_name=settings.QDRANT_COLLECTION_NAME,
                limit=1000,
                offset=offset,
                with_payload=False,
                with_vectors=False,
            )
            for p in scroll_res:
                existing_ids.add(str(p.id))
            if next_offset is None or not scroll_res:
                break
            offset = next_offset
        except Exception as e:
            print(f"Error scrolling existing IDs: {e}")
            break

    remaining = [v for v in all_venues if str(v.id) not in existing_ids]

    print(f"Already synced : {len(existing_ids)}")
    print(f"Remaining      : {len(remaining)}")

    if not remaining:
        print("All venues already synced!")
        return

    upserted = 0
    for i, venue in enumerate(remaining):
        types = ", ".join(venue.venue_types or [])
        amenities = ", ".join(venue.amenities or [])
        activities = ", ".join(venue.suitable_activities or [])
        desc = (
            f"{venue.name} tai {venue.district or ''} {venue.city}. "
            f"Suc chua {venue.capacity_min}-{venue.capacity_max} nguoi. "
            f"Loai hinh: {types}. Tien ich: {amenities}. "
            f"Phu hop cho: {activities}. "
            f"Gia: {venue.price_per_person or 0} VND/nguoi. "
            f"Danh gia: {venue.avg_rating or 0}/5."
        )

        vector = embed_one(desc)
        if vector is None:
            print(f"  SKIP: {venue.name}")
            continue

        await ensure_shard_key(venue.city)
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
        if venue.latitude and venue.longitude:
            payload["geo"] = GeoPoint(lat=venue.latitude, lon=venue.longitude).model_dump()

        await client.upsert(
            collection_name=settings.QDRANT_COLLECTION_NAME,
            points=[{"id": str(venue.id), "vector": vector, "payload": payload}],
        )
        upserted += 1
        print(f"  [{upserted}/{len(remaining)}] OK: {venue.name} ({venue.city})", flush=True)
        time.sleep(0.7)  # ~85 req/min, safely under free-tier 100 RPM

    info = await client.get_collection(settings.QDRANT_COLLECTION_NAME)
    print(f"\nDone! Total vectors in Qdrant: {info.points_count}")


asyncio.run(main())
