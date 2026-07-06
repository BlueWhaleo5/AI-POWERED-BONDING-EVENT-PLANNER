"""
Venues API Router
GET /venues/search — semantic search
GET /venues/{id}   — venue detail
POST /venues/seed  — trigger OSM data seed (admin only)
"""
import uuid
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.session import get_db, AsyncSessionLocal
from app.models.models import Venue, User
from app.schemas.schemas import VenueSearchRequest, VenueResponse, VenueSearchResult
from app.services.venue.search import search_venues
from app.services.scraper.venue_scraper import run_foody_seed
from app.core.security import get_current_user

router = APIRouter(prefix="/venues", tags=["Venues"])


@router.post("/search", response_model=list[VenueSearchResult])
async def semantic_search(
    request: VenueSearchRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Semantic venue search using Gemini embeddings + Qdrant."""
    return await search_venues(request, db)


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


@router.post("/seed/foody", status_code=202)
async def seed_from_foody(
    background_tasks: BackgroundTasks,
    city: str = "Ho Chi Minh City",
    limit: int = 100,
    current_user: User = Depends(get_current_user),
):
    """
    Trigger a background Foody data seed job.
    Admin only.
    """
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")

    async def _run_seed_with_own_session():
        async with AsyncSessionLocal() as seed_db:
            await run_foody_seed(seed_db, city, limit)

    background_tasks.add_task(_run_seed_with_own_session)
    return {"message": f"Foody seed started for {city}, limit={limit}. Running in background."}
