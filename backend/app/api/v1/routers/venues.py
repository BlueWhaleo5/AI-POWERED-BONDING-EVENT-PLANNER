"""
Venues API Router
GET /venues/search — semantic search
GET /venues/{id}   — venue detail
"""
import uuid
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.session import get_db, AsyncSessionLocal
from app.models.models import Venue, User
from app.schemas.schemas import VenueSearchRequest, VenueResponse, VenueSearchResult
from app.services.venue.search import search_venues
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
