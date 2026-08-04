"""
Venue Search Service using Qdrant + Gemini Embedding (Free)
Optionally reranks results with Cohere Rerank v3 for better precision.
"""
import asyncio
import uuid
import random
import unicodedata
import logging
import google.generativeai as genai
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Filter, FieldCondition, MatchValue, MatchAny, Range, SearchRequest,
    GeoPoint, ShardKeySelector,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, func
from app.core.config import get_settings
from app.models.models import Venue
from app.schemas.schemas import VenueSearchRequest, VenueSearchResult, VenueResponse
from app.db.qdrant import get_qdrant_client, ensure_shard_key

logger = logging.getLogger(__name__)

settings = get_settings()
genai.configure(api_key=settings.GOOGLE_API_KEY)

# Venue.capacity_min/capacity_max schema defaults (see models.py). Every
# venue currently in the DB has exactly these values — capacity data was
# never actually populated by the scraper/import — so enforcing them as a
# real range would silently exclude EVERY venue for any requested capacity
# outside [10, 500] (most commonly: any small team under 10 people, a very
# common case for trainings/leadership offsites). Treated as "unknown,
# don't filter on it" everywhere capacity is checked in this module.
_CAPACITY_MIN_DEFAULT = 10
_CAPACITY_MAX_DEFAULT = 500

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


def _weighted_sample_without_replacement(items: list, weights: list[float], k: int) -> list:
    """
    Efraimidis-Spirakis weighted random sampling without replacement:
    higher-weight items are more likely to be picked, but not guaranteed —
    unlike a plain top-k slice, which is fully deterministic for identical
    inputs (see search_venues below for why that determinism was a problem).
    """
    if k >= len(items):
        return list(items)
    keyed = [(random.random() ** (1.0 / max(w, 1e-6)), item) for item, w in zip(items, weights)]
    keyed.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in keyed[:k]]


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
    # genai.embed_content is a blocking network call with no async variant —
    # calling it directly here would stall the whole FastAPI event loop for
    # its duration on every search request. Offload to a worker thread.
    result = await asyncio.to_thread(
        genai.embed_content,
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

        # Pull a wider pool than needed and randomly sample down — a bare
        # `.limit(request.limit)` with no ORDER BY returns rows in a stable
        # (effectively insertion) order, so it would always hand back the
        # same venues on every call, same determinism problem as the
        # Qdrant path above.
        pool_limit = max(request.limit * 3, 15)
        db_stmt = select(Venue).where(*conditions).limit(pool_limit)
        fallback_res = await db.execute(db_stmt)
        fallback_venues = list(fallback_res.scalars().all())

        # If strict amenities match returns 0, try without strict array overlap to be resilient
        if not fallback_venues and request.amenities:
            fallback_stmt = select(Venue).where(
                Venue.city == city,
                (Venue.venue_types.op("&&")(request.venue_types)) if request.venue_types else True
            ).limit(pool_limit)
            fallback_res = await db.execute(fallback_stmt)
            fallback_venues = list(fallback_res.scalars().all())

        if len(fallback_venues) > request.limit:
            fallback_venues = random.sample(fallback_venues, request.limit)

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

    # Filter by capacity — see _CAPACITY_MIN_DEFAULT/_CAPACITY_MAX_DEFAULT for
    # why the schema-default sentinel values are treated as "unknown, don't
    # filter on it" rather than a genuine constraint.
    if request.capacity:
        results = [
            r for r in results
            if (r.payload.get("capacity_min", 0) in (0, _CAPACITY_MIN_DEFAULT) or r.payload.get("capacity_min", 0) <= request.capacity)
            and (r.payload.get("capacity_max", 9999) in (9999, _CAPACITY_MAX_DEFAULT) or r.payload.get("capacity_max", 9999) >= request.capacity)
        ]

    # ── Cohere Rerank (Pro-plan perk, optional, graceful fallback) ───────────
    # Rerank the whole candidate pool (not just top `limit`) so the diversity
    # sampling below has a meaningfully-scored pool to draw from.
    if request.use_rerank:
        results = await _rerank_with_cohere(query_text, results, len(results))

    # ── Diversify the final selection ─────────────────────────────────────
    # A plain "top N by score" slice is fully deterministic: for the same (or
    # similar) city/team_size/budget query, the embedding and ranking come out
    # the same every time, so the #1-ranked venue — e.g. one specific hotel —
    # gets recommended in every proposal. Weighted random sampling still
    # favors higher-ranked results but doesn't guarantee the identical set
    # run after run, so other good venues in the DB actually get surfaced.
    pool_size = min(len(results), max(request.limit * 3, 10))
    pool = results[:pool_size]
    weights = [1.0 / (i + 1) for i in range(len(pool))]  # rank-based: #1 favored, not guaranteed
    sampled = _weighted_sample_without_replacement(pool, weights, request.limit)
    sampled_ids = {id(r) for r in sampled}
    # Keep the sampled subset in relevance order for a sensible display order
    results = [r for r in pool if id(r) in sampled_ids]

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


async def search_venues_by_type_pattern(
    city: str,
    type_keywords: list[str],
    limit: int,
    db: AsyncSession,
    capacity: int | None = None,
    max_price_per_person: float | None = None,
) -> list[VenueSearchResult]:
    """
    Category-scoped venue lookup via SUBSTRING match on venue_types,
    bypassing Qdrant entirely.

    Qdrant's venue_types filter (MatchAny, used in `search_venues` above)
    only does EXACT value matching against array elements. The real DB
    taxonomy (Google-Places-style tags) has hundreds of cuisine/type-specific
    subtypes that all suffix a base category — e.g. "seafood_restaurant",
    "vietnamese_restaurant", "pho_restaurant", "resort_hotel",
    "historical_landmark", "buddhist_temple" — which an exact "restaurant"/
    "hotel"/"landmark" filter silently misses entirely, even though those
    are exactly the venues callers mean when they ask for that category.
    Substring matching against a handful of category root words correctly
    catches all of those variants without needing to enumerate every one.
    """
    city_norm = _normalize_city(city)
    pattern_clause = or_(*[
        func.array_to_string(Venue.venue_types, ",").ilike(f"%{kw}%")
        for kw in type_keywords
    ])
    conditions = [Venue.city == city_norm, pattern_clause]
    if capacity:
        # See _CAPACITY_MIN_DEFAULT/_CAPACITY_MAX_DEFAULT — the schema
        # default is treated as "unknown", not a real constraint, so it
        # never excludes a venue on its own.
        conditions.append(or_(Venue.capacity_min <= capacity, Venue.capacity_min == _CAPACITY_MIN_DEFAULT))
        conditions.append(or_(Venue.capacity_max >= capacity, Venue.capacity_max == _CAPACITY_MAX_DEFAULT))
    if max_price_per_person:
        conditions.append(
            (Venue.price_per_person == None) | (Venue.price_per_person <= max_price_per_person)  # noqa: E711
        )

    # Fetch a wider pool than requested, ordered by quality, then weighted-
    # sample down to `limit` — a plain "ORDER BY quality DESC LIMIT N" would
    # be fully deterministic, so every proposal generated for the same city
    # would always get handed the exact same top-scored hotel/restaurant/
    # activity every single time (the "AI always recommends the same venue"
    # complaint this was already fixed for in search_venues above — this
    # function needs the identical fix, not just the identical bug).
    pool_size = max(limit * 3, 15)
    stmt = (
        select(Venue)
        .where(*conditions)
        .order_by(Venue.data_quality_score.desc(), Venue.avg_rating.desc().nulls_last())
        .limit(pool_size)
    )
    result = await db.execute(stmt)
    pool = list(result.scalars().all())
    weights = [1.0 / (i + 1) for i in range(len(pool))]  # rank-based: top-scored favored, not guaranteed
    sampled = _weighted_sample_without_replacement(pool, weights, limit)
    return [
        VenueSearchResult(venue=VenueResponse.model_validate(v), relevance_score=1.0)
        for v in sampled
    ]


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

        # co.rerank() is the blocking sync SDK (no async client used here) —
        # offload so a slow Cohere call doesn't stall the event loop for
        # every other in-flight request.
        response = await asyncio.to_thread(
            co.rerank,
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
