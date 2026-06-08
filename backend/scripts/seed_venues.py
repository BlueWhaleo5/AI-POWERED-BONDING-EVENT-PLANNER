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
        ("Ho Chi Minh City", 200),
        ("Phan Thiet", 200),
        ("Nha Trang", 100),
        ("Vung Tau", 300),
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
