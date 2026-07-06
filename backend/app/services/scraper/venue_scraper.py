"""
Local Venue Scraper - Foody Primary Source
"""
import asyncio
import uuid
from datetime import datetime, timezone
import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.models import Venue
from app.services.storage import upload_image, upload_raw_data, ensure_bucket
from app.utils.geo import within_radius
from app.core.config import get_settings
from app.services.scraper.foody_index import load_foody_index, get_foody_images

settings = get_settings()

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}

# Mapping Foody Categories -> BONDAI venue_types
FOODY_CATEGORY_MAPPING = {
    "nhà hàng": "restaurant",
    "quán ăn": "restaurant",
    "ăn vặt/vỉa hè": "street_food",
    "café/dessert": "cafe",
    "tiệm bánh": "cafe",
    "bar/pub": "bar",
    "khu giải trí": "entertainment",
    "karaoke": "karaoke",
    "khách sạn": "hotel",
    "resort": "resort",
    "homestay": "homestay",
    "du lịch": "travel",
    "dịch vụ": "service",
    "shop/boutique": "service",
}

def _map_categories(foody_cats: list[str]) -> list[str]:
    res = []
    for c in foody_cats:
        cl = c.lower()
        if cl in FOODY_CATEGORY_MAPPING:
            res.append(FOODY_CATEGORY_MAPPING[cl])
    if not res:
        res.append("restaurant") # default
    return list(set(res))

def _compute_data_quality_score(venue: dict) -> float:
    score = 0.1
    if venue.get("address"): score += 0.15
    if venue.get("image_urls"): score += 0.20
    if venue.get("avg_rating"): score += 0.15
    if venue.get("price_per_person"): score += 0.15
    if venue.get("review_count", 0) > 10: score += 0.1
    return round(min(score, 1.0), 2)

def _apply_category_fallbacks(venues: list[dict]) -> list[dict]:
    """
    Apply local heuristic-based estimation for missing ratings and prices.
    Uses category defaults, keyword heuristics, and deterministically varies values.
    """
    defaults = {
        "restaurant": {"rating": 4.1, "price": 150_000},
        "cafe": {"rating": 4.2, "price": 45_000},
        "hotel": {"rating": 4.0, "price": 400_000},
        "homestay": {"rating": 4.2, "price": 250_000},
        "resort": {"rating": 4.5, "price": 1_200_000},
        "street_food": {"rating": 4.0, "price": 25_000},
        "bar": {"rating": 4.3, "price": 300_000},
        "entertainment": {"rating": 4.4, "price": 200_000},
        "travel": {"rating": 4.5, "price": 0},
    }
    
    for v in venues:
        cat = "restaurant"
        if v.get("venue_types"):
            for vt in v["venue_types"]:
                if vt in defaults:
                    cat = vt
                    break
                    
        cfg = defaults.get(cat, {"rating": 4.0, "price": 100_000})
        base_rating = cfg["rating"]
        base_price = cfg["price"]
        
        name = v.get("name", "")
        modifier = (len(name) % 5) - 2 # -2, -1, 0, 1, 2
        
        est_rating = round(min(5.0, max(1.0, base_rating + (modifier * 0.1))), 1)
        est_price = int(base_price * (1.0 + (modifier * 0.07)))
        est_price = round(est_price / 5000) * 5000
            
        if v.get("avg_rating") is None:
            v["avg_rating"] = est_rating
            v.setdefault("data_sources", {})["fallback_default"] = True
        if v.get("price_per_person") is None:
            v["price_per_person"] = est_price
            v.setdefault("data_sources", {})["fallback_default"] = True
            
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
        nearby = result.scalars().first()
        if nearby:
            return nearby

    return None

async def save_venues_to_db(venues_data: list[dict], db: AsyncSession) -> int:
    from app.workers.embedding_tasks import embed_and_index_venue

    saved = 0
    pending_index_ids: list[str] = []
    for v in venues_data:
        if not v.get("name") or not v.get("city"):
            continue

        try:
            # Each venue gets its own SAVEPOINT so a failure here only rolls
            # back this venue's changes, not the whole batch's prior flushes.
            async with db.begin_nested():
                existing = await _find_duplicate(
                    v["name"], v["city"], v.get("latitude"), v.get("longitude"), db
                )

                if existing:
                    existing.data_sources = {**existing.data_sources, **v.get("data_sources", {})}
                    existing.data_quality_score = max(
                        existing.data_quality_score or 0,
                        v.get("data_quality_score", 0),
                    )
                    if v.get("image_urls"):
                        new_images = await _process_variant_images(v.get("image_urls", []))
                        existing.image_urls = list(dict.fromkeys((existing.image_urls or []) + new_images))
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
                await db.flush()

                pending_index_ids.append(str(venue.id))
                saved += 1

        except Exception as e:
            safe_name = v.get('name', '').encode('utf-8', 'replace').decode('utf-8')
            print(f"Skipped venue '{safe_name}': {e}".encode('cp1252', 'replace').decode('cp1252'))
            continue

    await db.commit()

    for venue_id in pending_index_ids:
        embed_and_index_venue.delay(venue_id)

    print(f"Saved {saved}/{len(venues_data)} venues to DB (embedding queued for Qdrant)")
    return saved


async def run_foody_seed(db: AsyncSession, city: str = "Ho Chi Minh City", limit: int = 200):
    """Main entry point: Read Foody JSON -> parse & fetch gallery -> save -> async embed."""
    city_slug_map = {
        "ho chi minh city": "ho-chi-minh",
        "hanoi": "ha-noi",
        "da nang": "da-nang",
        "vung tau": "vung-tau",
        "phan thiet": "binh-thuan", # Foody maps Phan Thiet under Binh Thuan
        "da lat": "lam-dong",
    }
    city_slug = city_slug_map.get(city.lower(), "ho-chi-minh")

    print(f"Pulling venues from Foody index for {city} (slug: {city_slug})...")
    
    # Load local JSON index
    index = await load_foody_index(city_slug=city_slug)
    if not index:
        print(f"⚠️  No Foody index found for {city_slug}. Please run `python -m app.services.scraper.foody_bulk_crawler --city {city_slug}` first.")
        return

    raw_venues = list(index.values())
    if limit > 0 and limit < len(raw_venues):
        raw_venues = raw_venues[:limit]

    print(f"Got {len(raw_venues)} venues from Foody Index.")

    venues = []
    for i, fv in enumerate(raw_venues):
        venue = {
            "name": fv.get("name"),
            "city": city, # Force the city name the user passed
            "district": fv.get("district"),
            "address": fv.get("address", ""),
            "latitude": fv.get("latitude"),
            "longitude": fv.get("longitude"),
            "avg_rating": fv.get("avg_rating"),
            "review_count": fv.get("review_count", 0),
            "venue_types": _map_categories(fv.get("categories", [])),
            "image_urls": [],
            "data_sources": {"foody_id": fv.get("foody_id"), "foody_slug": fv.get("slug")},
        }

        # Attempt to fetch high-res gallery images
        imgs, _ = await get_foody_images(
            name=venue["name"],
            lat=venue["latitude"],
            lon=venue["longitude"],
            max_images=5,
        )

        if imgs:
            venue["image_urls"] = imgs
        elif fv.get("picture_path"):
            venue["image_urls"] = [fv["picture_path"]]

        venues.append(venue)
        
        if (i + 1) % 10 == 0:
            print(f"  Processed {i+1}/{len(raw_venues)} venues...")
            await asyncio.sleep(0.5)

    # Backup logic
    venues = _apply_category_fallbacks(venues)
    for v in venues:
        v["data_quality_score"] = _compute_data_quality_score(v)

    await save_venues_to_db(venues, db)
