import asyncio
from app.db.session import AsyncSessionLocal
from sqlalchemy import select
from app.models.models import Venue

async def run():
    async with AsyncSessionLocal() as db:
        res = await db.execute(select(Venue.name, Venue.image_urls).limit(5))
        for row in res.all():
            print(f"Venue: {row.name}")
            print(f"Images: {row.image_urls}")

if __name__ == "__main__":
    asyncio.run(run())
