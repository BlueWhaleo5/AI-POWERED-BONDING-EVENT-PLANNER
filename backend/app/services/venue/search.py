"""
Venue Search Service using Qdrant + Gemini Embedding (Free)
"""
import uuid
import google.generativeai as genai
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Filter, FieldCondition, MatchValue, Range, SearchRequest,
    GeoPoint, ShardKeySelector,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_
from app.core.config import get_settings
from app.models.models import Venue
from app.schemas.schemas import VenueSearchRequest, VenueSearchResult, VenueResponse
from app.db.qdrant import get_qdrant_client, ensure_shard_key

settings = get_settings()
genai.configure(api_key=settings.GOOGLE_API_KEY)


async def embed_text(text: str) -> list[float]:
    """Generate embedding using Gemini text-embedding-004 (FREE)."""
    result = genai.embed_content(
        model=settings.EMBEDDING_MODEL,
        content=text,
        task_type="retrieval_query",
    )
    return result["embedding"]


async def upsert_venue_to_qdrant(venue: Venue) -> None:
    """Embed a venue's description and upsert into Qdrant."""
    client = get_qdrant_client()

    # Build rich text description for embedding
    description = (
        f"{venue.name} tại {venue.district or ''} {venue.city}. "
        f"Sức chứa {venue.capacity_min}–{venue.capacity_max} người. "
        f"Loại hình: {', '.join(venue.venue_types)}. "
        f"Tiện ích: {', '.join(venue.amenities)}. "
        f"Phù hợp cho: {', '.join(venue.suitable_activities)}. "
        f"Giá: {venue.price_per_person or 'liên hệ'} VNĐ/người. "
        f"Đánh giá: {venue.avg_rating or 'N/A'}/5."
    )

    vector = await embed_text(description)

    payload = {
        "venue_id": str(venue.id),
        "name": venue.name,
        "city": venue.city,
        "district": venue.district,
        "capacity_min": venue.capacity_min,
        "capacity_max": venue.capacity_max,
        "price_per_person": venue.price_per_person,
        "venue_types": venue.venue_types,
        "amenities": venue.amenities,
        "avg_rating": venue.avg_rating,
        "data_quality_score": venue.data_quality_score,
    }
    if venue.latitude is not None and venue.longitude is not None:
        # GeoPoint payload backed by the `geo` payload index — enables
        # GeoRadius/GeoBoundingBox filters (e.g. "within 5km of here").
        payload["geo"] = GeoPoint(lat=venue.latitude, lon=venue.longitude).model_dump()

    # Route to this province's shard — every search is already scoped by
    # `city`, so co-locating its vectors keeps ANN search fast at scale.
    await ensure_shard_key(venue.city)

    await client.upsert(
        collection_name=settings.QDRANT_COLLECTION_NAME,
        points=[{"id": str(venue.id), "vector": vector, "payload": payload}],
        shard_key_selector=venue.city,
    )


async def search_venues(
    request: VenueSearchRequest,
    db: AsyncSession,
) -> list[VenueSearchResult]:
    """Semantic search: embed query → Qdrant ANN → filter → enrich from Postgres."""
    client = get_qdrant_client()

    # Build and embed search query
    query_text = request.query + f" tại {request.city}"
    if request.capacity:
        query_text += f" cho {request.capacity} người"
    if request.max_price_per_person:
        query_text += f" ngân sách tối đa {request.max_price_per_person}k/người"

    query_vector = await embed_text(query_text)

    # Build Qdrant filters. `city` is also enforced via shard_key_selector
    # below (so the ANN search only ever touches that province's shard); we
    # keep the payload condition too as a safety net against any future point
    # that ends up mis-sharded.
    must_conditions = [FieldCondition(key="city", match=MatchValue(value=request.city))]
    if request.max_price_per_person:
        must_conditions.append(
            FieldCondition(key="price_per_person", range=Range(lte=request.max_price_per_person))
        )
    if request.venue_types:
        must_conditions.append(
            FieldCondition(key="venue_types", match=MatchValue(any=request.venue_types))
        )

    search_filter = Filter(must=must_conditions)

    # Make sure the shard for this province exists (no-op if it already does),
    # then route the ANN search straight to it.
    await ensure_shard_key(request.city)

    results = await client.search(
        collection_name=settings.QDRANT_COLLECTION_NAME,
        query_vector=query_vector,
        limit=request.limit * 3,  # Over-fetch for capacity filtering
        query_filter=search_filter,
        with_payload=True,
        shard_key_selector=request.city,
    )

    # Filter by capacity
    if request.capacity:
        results = [
            r for r in results
            if r.payload.get("capacity_min", 0) <= request.capacity <= r.payload.get("capacity_max", 9999)
        ]

    # Take top N
    results = results[: request.limit]

    # Enrich with full data from PostgreSQL
    venue_ids = [uuid.UUID(r.payload["venue_id"]) for r in results]
    score_map = {r.payload["venue_id"]: r.score for r in results}

    db_result = await db.execute(select(Venue).where(Venue.id.in_(venue_ids)))
    venues_db = {str(v.id): v for v in db_result.scalars().all()}

    search_results = []
    for r in results:
        vid = r.payload["venue_id"]
        venue = venues_db.get(vid)
        if venue:
            search_results.append(
                VenueSearchResult(
                    venue=VenueResponse.model_validate(venue),
                    relevance_score=round(r.score, 4),
                )
            )

    return search_results
