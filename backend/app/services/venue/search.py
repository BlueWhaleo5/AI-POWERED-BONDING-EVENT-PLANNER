"""
Venue Search Service using Qdrant + Gemini Embedding (Free)
Optionally reranks results with Cohere Rerank v3 for better precision.
"""
import uuid
import unicodedata
import logging
import google.generativeai as genai
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Filter, FieldCondition, MatchValue, MatchAny, Range, SearchRequest,
    GeoPoint, ShardKeySelector,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_
from app.core.config import get_settings
from app.models.models import Venue
from app.schemas.schemas import VenueSearchRequest, VenueSearchResult, VenueResponse
from app.db.qdrant import get_qdrant_client, ensure_shard_key

logger = logging.getLogger(__name__)

settings = get_settings()
genai.configure(api_key=settings.GOOGLE_API_KEY)

# Map Vietnamese city names (with or without diacritics) → canonical DB value
_CITY_ALIASES: dict[str, str] = {
    # Vũng Tàu
    "vũng tàu": "Vung Tau",
    "vung tau": "Vung Tau",
    "ba ria vung tau": "Vung Tau",
    "bà rịa vũng tàu": "Vung Tau",
    "ba ria": "Vung Tau",
    "bà rịa": "Vung Tau",
    # Hà Nội
    "hà nội": "Hanoi",
    "ha noi": "Hanoi",
    "hanoi": "Hanoi",
    # Hồ Chí Minh
    "hồ chí minh": "Ho Chi Minh City",
    "ho chi minh": "Ho Chi Minh City",
    "hcm": "Ho Chi Minh City",
    "sài gòn": "Ho Chi Minh City",
    "sai gon": "Ho Chi Minh City",
    "ho chi minh city": "Ho Chi Minh City",
    "hcmc": "Ho Chi Minh City",
    # Đà Nẵng
    "đà nẵng": "Da Nang",
    "da nang": "Da Nang",
    # Nha Trang / Khánh Hòa
    "nha trang": "Nha Trang",
    "khánh hòa": "Nha Trang",
    "khanh hoa": "Nha Trang",
    # Phan Thiết / Bình Thuận / Mũi Né
    "phan thiết": "Phan Thiet",
    "phan thiet": "Phan Thiet",
    "bình thuận": "Phan Thiet",
    "binh thuan": "Phan Thiet",
    "mũi né": "Phan Thiet",
    "mui ne": "Phan Thiet",
    # Đà Lạt / Lâm Đồng
    "đà lạt": "Da Lat",
    "da lat": "Da Lat",
    "lâm đồng": "Da Lat",
    "lam dong": "Da Lat",
}


def _normalize_city(city: str) -> str:
    """Return the canonical DB city name, accepting diacritics or aliases."""
    key = city.strip().lower()
    if key in _CITY_ALIASES:
        return _CITY_ALIASES[key]
    # Strip diacritics and try again
    stripped = unicodedata.normalize("NFD", key)
    stripped = "".join(c for c in stripped if unicodedata.category(c) != "Mn")
    return _CITY_ALIASES.get(stripped, city.strip())  # fallback: use as-is


async def embed_text(text: str) -> list[float]:
    """Generate embedding using Gemini gemini-embedding-001 (FREE)."""
    result = genai.embed_content(
        model=settings.EMBEDDING_MODEL,
        content=text,
        task_type="retrieval_query",
    )
    return result["embedding"]


async def upsert_venue_to_qdrant(venue: Venue) -> None:
    """Embed a venue's description and upsert into Qdrant."""
    client = get_qdrant_client()

    # Build rich text description for embedding (keep in sync with
    # sync_qdrant._build_description — both paths must produce identical text).
    name_str = venue.name
    if venue.name_en:
        name_str += f" ({venue.name_en})"
    description = (
        f"{name_str} tại {venue.district or ''} {venue.city}. "
        f"Sức chứa {venue.capacity_min}–{venue.capacity_max} người. "
        f"Loại hình: {', '.join(venue.venue_types or [])}. "
        f"Tiện ích: {', '.join(venue.amenities or [])}. "
        f"Phù hợp cho: {', '.join(venue.suitable_activities or [])}. "
        f"Giá: {venue.price_per_person or 'liên hệ'} VNĐ/người. "
        f"Đánh giá: {venue.avg_rating or 'N/A'}/5."
    )
    if venue.address:
        description += f" Địa chỉ: {venue.address}."

    vector = await embed_text(description)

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
        # GeoPoint payload backed by the `geo` payload index — enables
        # GeoRadius/GeoBoundingBox filters (e.g. "within 5km of here").
        payload["geo"] = GeoPoint(lat=venue.latitude, lon=venue.longitude).model_dump()

    await client.upsert(
        collection_name=settings.QDRANT_COLLECTION_NAME,
        points=[{"id": str(venue.id), "vector": vector, "payload": payload}],
    )



async def search_venues(
    request: VenueSearchRequest,
    db: AsyncSession,
) -> list[VenueSearchResult]:
    """Semantic search: embed query → Qdrant ANN → filter → Cohere rerank → Postgres enrich."""
    client = get_qdrant_client()

    # Normalize city name to match DB values (accept Vietnamese diacritics/aliases)
    city = _normalize_city(request.city)

    # Build and embed search query
    query_text = request.query + f" tại {city}"
    if request.capacity:
        query_text += f" cho {request.capacity} người"
    if request.max_price_per_person:
        query_text += f" ngân sách tối đa {request.max_price_per_person}k/người"

    try:
        query_vector = await embed_text(query_text)

        must_conditions = [FieldCondition(key="city", match=MatchValue(value=city))]
        if request.max_price_per_person:
            must_conditions.append(
                FieldCondition(key="price_per_person", range=Range(lte=request.max_price_per_person))
            )
        if request.venue_types:
            must_conditions.append(
                FieldCondition(key="venue_types", match=MatchAny(any=request.venue_types))
            )

        search_filter = Filter(must=must_conditions)
        ann_limit = max(request.limit * 4, 20)

        response = await client.query_points(
            collection_name=settings.QDRANT_COLLECTION_NAME,
            query=query_vector,
            limit=ann_limit,
            query_filter=search_filter,
            with_payload=True,
        )
        results = response.points

        # Post-filter by amenities in Python safely without failing Qdrant
        if request.amenities and results:
            target_amens = [a.lower() for a in request.amenities]
            filtered_results = [
                r for r in results
                if any(
                    any(ta in amen.lower() or amen.lower() in ta for amen in r.payload.get("amenities", []))
                    for ta in target_amens
                )
            ]
            if filtered_results:
                results = filtered_results
    except Exception as e:
        logger.warning(f"Semantic search / Qdrant query failed: {e}. Falling back to DB.")
        results = None

    async def _db_fallback() -> list[VenueSearchResult]:
        conditions = [Venue.city == city]
        if request.max_price_per_person:
            conditions.append(
                (Venue.price_per_person == None) | (Venue.price_per_person <= request.max_price_per_person)  # noqa: E711
            )
        if request.venue_types:
            conditions.append(Venue.venue_types.op("&&")(request.venue_types))
        if request.amenities:
            conditions.append(Venue.amenities.op("&&")(request.amenities))

        db_stmt = select(Venue).where(*conditions).limit(request.limit)
        fallback_res = await db.execute(db_stmt)
        fallback_venues = fallback_res.scalars().all()

        # If strict amenities match returns 0, try without strict array overlap to be resilient
        if not fallback_venues and request.amenities:
            fallback_stmt = select(Venue).where(
                Venue.city == city,
                (Venue.venue_types.op("&&")(request.venue_types)) if request.venue_types else True
            ).limit(request.limit)
            fallback_res = await db.execute(fallback_stmt)
            fallback_venues = fallback_res.scalars().all()

        return [
            VenueSearchResult(
                venue=VenueResponse.model_validate(v),
                relevance_score=1.0,
            ) for v in fallback_venues
        ]

    # If Qdrant is empty or returns no results (e.g. data not synced yet), fallback to DB
    if not results:
        logger.warning(f"Qdrant returned 0 results for '{query_text}'. Falling back to DB.")
        return await _db_fallback()

    # Filter by capacity
    if request.capacity:
        results = [
            r for r in results
            if r.payload.get("capacity_min", 0) <= request.capacity <= r.payload.get("capacity_max", 9999)
        ]

    # ── Cohere Rerank (Pro-plan perk, optional, graceful fallback) ───────────
    if request.use_rerank:
        results = await _rerank_with_cohere(query_text, results, request.limit)
    else:
        results = results[:request.limit]

    # Enrich with full data from PostgreSQL (skip any malformed/legacy points
    # missing a valid venue_id instead of crashing the whole search)
    venue_ids = []
    for r in results:
        vid = r.payload.get("venue_id")
        if not vid:
            continue
        try:
            venue_ids.append(uuid.UUID(vid))
        except (ValueError, TypeError):
            logger.warning(f"Skipping Qdrant point with invalid venue_id payload: {vid!r}")
    score_map = {r.payload["venue_id"]: r.score for r in results if r.payload.get("venue_id")}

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

    # Qdrant matched points, but NONE of their venue_id payloads exist in Postgres
    # anymore — a stale/orphaned index (e.g. after a bulk venue re-import changed
    # every UUID, and the re-sync hasn't fully caught up yet). Rather than return
    # an empty result to the user, fall back to a direct DB filter search.
    if not search_results and results:
        logger.warning(
            f"Qdrant returned {len(results)} points for '{query_text}' but none "
            "hydrated from Postgres (stale index). Falling back to DB."
        )
        return await _db_fallback()

    return search_results


async def _rerank_with_cohere(query: str, results: list, limit: int) -> list:
    """
    Optional Cohere Rerank v3 step.

    - Takes Qdrant ANN candidate list (up to 20).
    - Calls Cohere rerank-english-v3.0 to reorder by semantic relevance.
    - Falls back to ANN order (top-N) if key is missing, quota exceeded, or any error.
    - Never blocks or crashes the search pipeline.
    """
    if not settings.COHERE_API_KEY or not results:
        return results[:limit]

    try:
        import cohere
        co = cohere.Client(api_key=settings.COHERE_API_KEY)

        # Build document list from Qdrant payload for reranking
        documents = [
            (
                f"{r.payload.get('name', '')} — "
                f"{', '.join(r.payload.get('venue_types', []))} — "
                f"Suc chua {r.payload.get('capacity_min', '?')}-{r.payload.get('capacity_max', '?')} nguoi — "
                f"Gia {r.payload.get('price_per_person', 'lien he')}/nguoi"
            )
            for r in results
        ]

        response = co.rerank(
            model="rerank-multilingual-v3.0",  # multilingual supports Vietnamese
            query=query,
            documents=documents,
            top_n=limit,
        )

        # Reorder results according to Cohere's ranking
        reranked = []
        for item in response.results:
            original = results[item.index]
            # Inject Cohere relevance score, keep Qdrant score as-is for enrichment
            original.score = round(item.relevance_score, 4)
            reranked.append(original)

        logger.info(f"Cohere rerank: {len(results)} → {len(reranked)} results for query='{query[:60]}'")
        return reranked

    except Exception as e:
        # Quota exceeded, network error, invalid key, etc. — silently fall back
        logger.warning(f"Cohere rerank failed (fallback to ANN): {e}")
        return results[:limit]
