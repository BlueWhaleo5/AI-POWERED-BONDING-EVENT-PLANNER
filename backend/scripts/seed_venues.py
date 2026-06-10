"""
Seed Script
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.db.session import AsyncSessionLocal
from app.services.scraper.venue_scraper import run_foody_seed


async def main():
    # We set limit=0 to ingest all venues available in the Foody JSON index
    cities = [
        ("Ho Chi Minh City", 0),
        ("Vung Tau", 0),
        ("Phan Thiet", 0),
        ("Da Lat", 0)
    ]
    async with AsyncSessionLocal() as db:
        for city, limit in cities:
            print(f"\n{'='*50}")
            print(f"Seeding: {city} (Foody Primary Source)")
            print("="*50)
            await run_foody_seed(db, city=city, limit=limit)
            print(f"[Done] Finished seeding {city}\n")
            await asyncio.sleep(5)

    print("\n[Finished] All cities seeded!")


if __name__ == "__main__":
    asyncio.run(main())
