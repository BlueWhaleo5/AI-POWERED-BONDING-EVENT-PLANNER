"""
Seed Script
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.db.session import AsyncSessionLocal
from app.services.scraper.venue_scraper import run_osm_seed


async def main():
    cities = [
        ("Ho Chi Minh City", 300),
        ("Hanoi", 200),
        ("Da Nang", 100),
    ]
    async with AsyncSessionLocal() as db:
        for city, limit in cities:
            print(f"\n{'='*50}")
            print(f"Seeding: {city} (up to {limit} venues)")
            print("="*50)
            await run_osm_seed(db, city=city, limit=limit)
            print(f"✅ Done with {city}\n")
            await asyncio.sleep(5)

    print("\n🎉 All cities seeded!")


if __name__ == "__main__":
    asyncio.run(main())
