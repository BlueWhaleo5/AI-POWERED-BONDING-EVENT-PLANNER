"""Check what error venues/search throws and why."""
import asyncio
from app.schemas.schemas import VenueSearchRequest
from app.services.venue.search import search_venues
from app.db.session import AsyncSessionLocal

async def main():
    req = VenueSearchRequest(
        query="nhà hàng tổ chức tiệc",
        city="Ho Chi Minh City",
        limit=5,
    )
    async with AsyncSessionLocal() as db:
        try:
            results = await search_venues(req, db)
            print(f"OK — {len(results)} results")
        except Exception as e:
            import traceback
            traceback.print_exc()

asyncio.run(main())
