"""
Local Venue Scraper
"""
import asyncio
import json
import re
import uuid
from datetime import datetime, timezone
import httpx
from bs4 import BeautifulSoup
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.models import Venue
from app.services.storage import upload_image, upload_raw_data, ensure_bucket
from app.utils.geo import within_radius
from app.core.config import get_settings

settings = get_settings()

REQUEST_DELAY = 3.0

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}


async def scrape_foody_venue(url: str) -> dict | None:
    """
    Scrape a single Foody.vn venue page for basic info.
    Foody renders basic data in HTML (no JS needed for name/address/rating).
    """
    async with httpx.AsyncClient(headers=HEADERS, timeout=15.0, follow_redirects=True) as client:
        try:
            resp = await client.get(url)
            resp.raise_for_status()
        except Exception as e:
            print(f"❌ Failed to fetch {url}: {e}")
            return None

    soup = BeautifulSoup(resp.text, "lxml")

    # Extract structured data from JSON-LD if available (most reliable)
    ld_tag = soup.find("script", {"type": "application/ld+json"})
    if ld_tag:
        try:
            ld = json.loads(ld_tag.string)
            return {
                "name": ld.get("name", ""),
                "address": ld.get("address", {}).get("streetAddress", ""),
                "city": "Ho Chi Minh City",
                "avg_rating": float(ld.get("aggregateRating", {}).get("ratingValue", 0) or 0),
                "review_count": int(ld.get("aggregateRating", {}).get("reviewCount", 0) or 0),
                "image_urls": [ld.get("image")] if ld.get("image") else [],
                "venue_types": ["restaurant"],
                "data_sources": {"foody_url": url},
            }
        except Exception:
            pass

    # Fallback: parse HTML directly
    name = soup.find("h1")
    address_tag = soup.find(class_=re.compile(r"address|location", re.I))
    rating_tag = soup.find(class_=re.compile(r"rating|score", re.I))

    if not name:
        return None

    return {
        "name": name.get_text(strip=True),
        "address": address_tag.get_text(strip=True) if address_tag else "",
        "city": "Ho Chi Minh City",
        "avg_rating": float(rating_tag.get_text(strip=True).split()[0]) if rating_tag else None,
        "image_urls": [],
        "venue_types": ["restaurant"],
        "data_sources": {"foody_url": url},
    }


async def scrape_osm_venues(city: str = "Ho Chi Minh City", limit: int = 200) -> list[dict]:
    """
    Pull venue data from OpenStreetMap Overpass API (100% FREE, no key needed).
    Returns restaurants, hotels, tourist spots.
    """
    # Map cities to their central bounding boxes to reduce query size and avoid timeout
    city_bboxes = {
        "ho chi minh city": "10.74,106.64,10.82,106.73",
        "hanoi": "20.99,105.78,21.06,105.88",
        "da nang": "16.02,108.16,16.09,108.26",
    }
    bbox = city_bboxes.get(city.lower(), "10.74,106.64,10.82,106.73")

    query = f"""
    [out:json][timeout:30];
    (
      node["amenity"="restaurant"][name]({bbox});
      node["amenity"="cafe"][name]({bbox});
      node["tourism"="hotel"][name]({bbox});
      node["tourism"="guest_house"][name]({bbox});
    );
    out body {limit};
    """

    overpass_urls = [
        "https://overpass-api.de/api/interpreter",
        "https://lz4.overpass-api.de/api/interpreter",
        "https://overpass.nchc.org.tw/api/interpreter",
    ]

    data = None
    async with httpx.AsyncClient(headers=HEADERS, timeout=40.0) as client:
        for url in overpass_urls:
            try:
                print(f"Trying Overpass API mirror: {url}...")
                resp = await client.post(url, data={"data": query})
                resp.raise_for_status()
                data = resp.json()
                print(f"Successfully fetched data from {url}")
                break
            except Exception as e:
                print(f"⚠️ Failed to fetch from {url}: {e}. Trying next mirror...")
                continue

    if not data:
        raise RuntimeError(f"All Overpass API mirrors failed to return data for {city}.")

    venues = []
    for element in data.get("elements", []):
        tags = element.get("tags", {})
        name = tags.get("name")
        if not name:
            continue

        amenity = tags.get("amenity", "")
        tourism = tags.get("tourism", "")
        venue_types = []
        if amenity == "restaurant":
            venue_types = ["restaurant"]
            suitable = ["gala_dinner", "team_gathering"]
        elif amenity == "cafe":
            venue_types = ["cafe"]
            suitable = ["workshop", "team_gathering"]
        elif tourism in ("hotel", "guest_house"):
            venue_types = ["hotel", "homestay"]
            suitable = ["offsite", "teambuilding"]
        else:
            venue_types = ["other"]
            suitable = []

        venues.append({
            "name": name,
            "address": tags.get("addr:full", tags.get("addr:street", "")),
            "city": city,
            "latitude": element.get("lat"),
            "longitude": element.get("lon"),
            "venue_types": venue_types,
            "suitable_activities": suitable,
            "amenities": [],
            "image_urls": [],
            "data_sources": {
                "osm_id": str(element.get("id")),
                "osm_type": element.get("type"),
            },
            "data_quality_score": 0.3,
        })

    return venues


async def _process_variant_images(image_urls: list[str]) -> list[str]:
    """Download images from remote URLs and re-upload to our own storage (MinIO)."""
    new_urls = []
    async with httpx.AsyncClient(headers=HEADERS, timeout=10.0) as client:
        for url in image_urls:
            if not url or not url.startswith("http"):
                continue
            try:
                resp = await client.get(url)
                if resp.status_code != 200:
                    continue

                filename = url.split("/")[-1].split("?")[0]
                if not filename:
                    filename = f"image_{uuid.uuid4().hex[:8]}.jpg"

                new_url = await upload_image(
                    data=resp.content,
                    filename=filename,
                    content_type=resp.headers.get("Content-Type", "image/jpeg"),
                )
                new_urls.append(new_url)
                await asyncio.sleep(0.5)
            except Exception as e:
                print(f"Skipped image upload for {url}: {e}")

    return new_urls


async def _find_duplicate(
    name: str,
    city: str,
    lat: float | None,
    lon: float | None,
    db: AsyncSession,
) -> Venue | None:
    """
    Detect duplicate venues before insert.
    1. Exact name match (case-insensitive) in the same city.
    2. Coordinate proximity (~100 m great-circle radius via PostGIS ST_DWithin)
       if lat/lon available — accurate at any latitude and able to use the
       GiST index on `location`, unlike a naive lat/lon bounding-box compare.
    """
    result = await db.execute(
        select(Venue).where(
            func.lower(Venue.name) == name.lower(),
            Venue.city == city,
        )
    )
    existing = result.scalar_one_or_none()
    if existing:
        return existing

    if lat is not None and lon is not None:
        result = await db.execute(
            select(Venue).where(
                Venue.city == city,
                within_radius(Venue.location, lat, lon, radius_meters=100),
            )
        )
        nearby = result.scalar_one_or_none()
        if nearby:
            return nearby

    return None


async def save_venues_to_db(venues_data: list[dict], db: AsyncSession) -> int:
    """
    Save scraped venues to PostgreSQL and dispatch async Qdrant indexing.
    Merges into existing record if a duplicate is detected.
    """
    from app.workers.embedding_tasks import embed_and_index_venue  # avoid circular import

    saved = 0
    # Collect ids to (re)index and dispatch them only after the transaction
    # commits — dispatching from inside the loop risks enqueuing Qdrant
    # upserts for rows that later get rolled back, leaving Postgres and
    # Qdrant out of sync.
    pending_index_ids: list[str] = []
    for v in venues_data:
        if not v.get("name") or not v.get("city"):
            continue

        try:
            existing = await _find_duplicate(
                v["name"], v["city"], v.get("latitude"), v.get("longitude"), db
            )

            if existing:
                # Merge: enrich sources, keep highest quality score, append new images
                existing.data_sources = {**existing.data_sources, **v.get("data_sources", {})}
                existing.data_quality_score = max(
                    existing.data_quality_score or 0,
                    v.get("data_quality_score", 0),
                )
                if v.get("image_urls"):
                    new_images = await _process_variant_images(v["image_urls"])
                    existing.image_urls = list(dict.fromkeys(existing.image_urls + new_images))
                await db.flush()
                pending_index_ids.append(str(existing.id))
                saved += 1
                continue

            venue = Venue(
                name=v["name"],
                city=v["city"],
                district=v.get("district"),
                address=v.get("address", ""),
                latitude=v.get("latitude"),
                longitude=v.get("longitude"),
                venue_types=v.get("venue_types", []),
                amenities=v.get("amenities", []),
                suitable_activities=v.get("suitable_activities", []),
                image_urls=[],
                avg_rating=v.get("avg_rating"),
                review_count=v.get("review_count", 0),
                capacity_min=v.get("capacity_min", 10),
                capacity_max=v.get("capacity_max", 100),
                price_per_person=v.get("price_per_person"),
                data_sources=v.get("data_sources", {}),
                data_quality_score=v.get("data_quality_score", 0.3),
                last_scraped_at=datetime.now(timezone.utc),
            )

            if v.get("image_urls"):
                venue.image_urls = await _process_variant_images(v["image_urls"])

            db.add(venue)
            await db.flush()  # Get the UUID for indexing once committed

            pending_index_ids.append(str(venue.id))
            saved += 1

        except Exception as e:
            print(f"Skipped venue '{v.get('name')}': {e}")
            await db.rollback()
            continue

    await db.commit()

    # Only enqueue Qdrant indexing once the rows are durably committed —
    # guarantees Postgres (source of truth) and Qdrant never drift apart.
    for venue_id in pending_index_ids:
        embed_and_index_venue.delay(venue_id)

    print(f"Saved {saved}/{len(venues_data)} venues to DB (embedding queued for Qdrant)")
    return saved


async def run_osm_seed(db: AsyncSession, city: str = "Ho Chi Minh City", limit: int = 200):
    """Main entry point: crawl OSM → store raw JSON → parse & save → async embed."""
    print(f"Pulling {limit} venues from OpenStreetMap for {city}...")
    venues = await scrape_osm_venues(city=city, limit=limit)
    print(f"Got {len(venues)} venues from OSM")

    # Store raw JSON before any processing so we can re-parse without re-crawling
    try:
        await ensure_bucket(settings.S3_BUCKET_RAW)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        raw_key = f"{city.lower().replace(' ', '_')}_{timestamp}.json"
        raw_url = await upload_raw_data(venues, source="osm", filename=raw_key)
        print(f"Raw data stored: {raw_url}")
    except Exception as e:
        print(f"⚠️  Raw storage failed (continuing): {e}")

    await save_venues_to_db(venues, db)
