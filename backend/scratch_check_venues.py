import asyncio
from app.db.session import AsyncSessionLocal
from sqlalchemy import select
from app.models.models import Venue

async def run():
    async with AsyncSessionLocal() as db:
        res = await db.execute(select(Venue.id, Venue.name, Venue.price_per_person, Venue.venue_types).limit(20))
        for row in res.all():
            print(row.name, "-", row.price_per_person, "-", row.venue_types)

if __name__ == "__main__":
    asyncio.run(run())
