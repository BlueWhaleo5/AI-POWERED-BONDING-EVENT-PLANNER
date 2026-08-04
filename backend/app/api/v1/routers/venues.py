"""
Venues API Router
GET /venues/search — semantic search
GET /venues/{id}   — venue detail
"""
import logging
import uuid
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.session import get_db, AsyncSessionLocal
from app.models.models import Venue, User
from app.schemas.schemas import VenueSearchRequest, VenueResponse, VenueSearchResult
from app.services.venue.search import search_venues
from app.core.security import get_current_user

from pydantic import BaseModel
from app.services.venue.knowledge_base import get_deterministic_venue_suggestions

router = APIRouter(prefix="/venues", tags=["Venues"])
logger = logging.getLogger(__name__)


class VenueSuggestionsRequest(BaseModel):
    city: str
    exclude_names: list[str] = []
    category: str = "all"
    limit: int = 12


@router.post("/search", response_model=list[VenueSearchResult])
async def semantic_search(
    request: VenueSearchRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Semantic venue search using Gemini embeddings + Qdrant."""
    return await search_venues(request, db)


@router.post("/suggestions")
async def get_suggestions(
    request: VenueSuggestionsRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Deterministic algorithmic venue suggestions (0 AI API calls required).
    Combines DB venues + local knowledge base, excluding venues already in schedule.
    """
    db_results = []
    exclude_set = {n.strip().lower() for n in request.exclude_names if n}
    try:
        from app.services.venue.search import _normalize_city
        norm_city = _normalize_city(request.city)
        query = select(Venue).where(Venue.city == norm_city)
        res = await db.execute(query.limit(20))
        db_venues = res.scalars().all()
        for v in db_venues:
            if v.name.strip().lower() not in exclude_set:
                db_results.append({
                    "name": v.name,
                    "type": v.venue_types[0] if v.venue_types else "Địa điểm",
                    "price_note": f"~{v.price_per_person:,.0f} VNĐ/người" if v.price_per_person else "Báo giá nhóm",
                    "description": v.address or "Địa điểm chất lượng tại địa phương",
                    "highlights": v.venue_types or [],
                    "rating": v.avg_rating,
                    "source": "db",
                })
    except Exception:
        # Falls through to knowledge-base-only results below (by design —
        # this endpoint should degrade, not fail, if the DB hiccups), but a
        # real DB outage must not look identical to "no venues matched" in
        # the logs.
        logger.exception(f"get_suggestions: DB venue lookup failed for city={request.city!r}")

    kb_results = get_deterministic_venue_suggestions(
        city=request.city,
        exclude_names=exclude_set,
        category=request.category,
        limit=request.limit,
    )

    combined = []
    added = set()
    for item in db_results + kb_results:
        n = item["name"].strip().lower()
        if n not in added and n not in exclude_set:
            added.add(n)
            combined.append(item)

    return combined[:request.limit]


@router.get("/{venue_id}", response_model=VenueResponse)
async def get_venue(
    venue_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(select(Venue).where(Venue.id == venue_id))
    venue = result.scalar_one_or_none()
    if not venue:
        raise HTTPException(status_code=404, detail="Venue not found")
    return venue

