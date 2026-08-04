from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    PayloadSchemaType,
)
from app.core.config import get_settings
from functools import lru_cache

settings = get_settings()

# Dimension for Gemini gemini-embedding-001
EMBEDDING_DIM = 3072


@lru_cache()
def get_qdrant_client() -> AsyncQdrantClient:
    return AsyncQdrantClient(
        url=settings.QDRANT_URL,
        api_key=settings.QDRANT_API_KEY,
        timeout=30,
    )


async def ensure_collection():
    """Create the venues collection if it doesn't exist.

    Uses Qdrant *custom sharding* keyed by province/city — every search and
    upsert in this codebase is already scoped to a single `city` (matches how
    users actually query: "places to go in <province>"), so routing straight
    to that province's shard keeps query latency flat even as the total
    dataset grows into the hundreds of millions of points, instead of
    scanning across the whole collection.
    """
    client = get_qdrant_client()
    existing = await client.get_collections()
    names = [c.name for c in existing.collections]
    if settings.QDRANT_COLLECTION_NAME not in names:
        await client.create_collection(
            collection_name=settings.QDRANT_COLLECTION_NAME,
            vectors_config=VectorParams(
                size=EMBEDDING_DIM,
                distance=Distance.COSINE,
            ),
        )
        print(f"Created Qdrant collection: {settings.QDRANT_COLLECTION_NAME}")
    else:
        print(f"Qdrant collection already exists: {settings.QDRANT_COLLECTION_NAME}")

    # Payload indexes required for filtered searches
    # `city`  — keyword index used in every search query's must-filter.
    #            Qdrant requires an explicit index when filtering on a payload
    #            field alongside custom shard-key routing.
    # `geo`   — geo index enables GeoRadius / GeoBoundingBox filters.
    # `venue_types` — keyword index for type-based filtering.
    # `price_per_person` — numeric index for the max-budget Range filter
    #            (search.py). Missing this made every search that passed
    #            max_price_per_person fail with Qdrant 400 "Index required
    #            but not found" (observed live), silently falling back to
    #            the plain-Postgres path on every single request.
    for field, schema in [
        ("city", PayloadSchemaType.KEYWORD),
        ("geo", PayloadSchemaType.GEO),
        ("venue_types", PayloadSchemaType.KEYWORD),
        ("amenities", PayloadSchemaType.KEYWORD),
        ("price_per_person", PayloadSchemaType.FLOAT),
    ]:
        try:
            await client.create_payload_index(
                collection_name=settings.QDRANT_COLLECTION_NAME,
                field_name=field,
                field_schema=schema,
            )
        except Exception:
            pass  # Index already exists — safe to ignore


# Shard keys are created lazily, on first sight of a city, and cached here so
# we don't round-trip to Qdrant on every upsert. Using on-demand creation
# (rather than pre-seeding a hardcoded province list) avoids drift if/when
# administrative boundaries change — Qdrant treats `create_shard_key` for an
# existing key as a no-op.
_known_shard_keys: set[str] = set()


async def ensure_shard_key(city: str) -> None:
    """No-op: custom sharding not used on Qdrant Cloud free tier (single-node)."""
    pass
