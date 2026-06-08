"""
Celery tasks for async embedding + Qdrant indexing.
Run worker: celery -A app.workers.celery_app worker --loglevel=info
"""
import asyncio
import uuid
from sqlalchemy import select
from app.workers.celery_app import celery_app
from app.db.session import AsyncSessionLocal
from app.models.models import Venue
from app.services.venue.search import upsert_venue_to_qdrant


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30, name="embed_and_index_venue")
def embed_and_index_venue(self, venue_id: str) -> None:
    """Fetch venue from PostgreSQL and upsert its embedding into Qdrant."""
    async def _run():
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Venue).where(Venue.id == uuid.UUID(venue_id)))
            venue = result.scalar_one_or_none()
            if venue:
                await upsert_venue_to_qdrant(venue)

    try:
        asyncio.run(_run())
    except Exception as exc:
        raise self.retry(exc=exc)
