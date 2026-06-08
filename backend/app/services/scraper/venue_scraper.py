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


# ─────────────────────────────────────────────────────────────────────────
# Venue category catalogue
# ─────────────────────────────────────────────────────────────────────────
# OSM tag(s) → our domain model, plus a *typical* capacity range per category.
# Listing every category explicitly (instead of one big restaurant-OR-cafe-OR-
# hotel query) is what lets us pull a *balanced* mix per city — previously Da
# Nang came back ~99% cafes simply because cafes dominate OSM's raw result
# order in that bbox. Asking for each category with its own `out body N` cap
# guarantees every category gets a fair shot regardless of raw OSM density.
OSM_CATEGORIES: dict[str, dict] = {
    "restaurant": {
        "tags": [("amenity", "restaurant")],
        "venue_types": ["restaurant"],
        "suitable_activities": ["gala_dinner", "team_gathering"],
        "capacity_range": (20, 150),
    },
    "cafe": {
        "tags": [("amenity", "cafe")],
        "venue_types": ["cafe"],
        "suitable_activities": ["workshop", "team_gathering"],
        "capacity_range": (10, 50),
    },
    "hotel": {
        "tags": [("tourism", "hotel")],
        "venue_types": ["hotel"],
        "suitable_activities": ["offsite", "teambuilding"],
        "capacity_range": (20, 200),
    },
    "homestay": {
        "tags": [("tourism", "guest_house")],
        "venue_types": ["homestay"],
        "suitable_activities": ["offsite", "teambuilding"],
        "capacity_range": (10, 60),
    },
    "resort": {
        "tags": [("tourism", "resort")],
        "venue_types": ["resort", "outdoor"],
        "suitable_activities": ["offsite", "teambuilding", "gala_dinner"],
        "capacity_range": (50, 500),
    },
    "conference": {
        "tags": [("amenity", "conference_centre"), ("amenity", "events_venue")],
        "venue_types": ["conference"],
        "suitable_activities": ["workshop", "teambuilding"],
        "capacity_range": (50, 1000),
    },
    "outdoor": {
        "tags": [("leisure", "park"), ("tourism", "camp_site"), ("natural", "beach")],
        "venue_types": ["outdoor"],
        "suitable_activities": ["teambuilding", "team_gathering", "offsite"],
        "capacity_range": (30, 300),
    },
}


def _build_balanced_overpass_query(bbox: str, per_category_limit: int) -> str:
    """
    One Overpass query, but each category gets its own group + `out body N`
    cap — so the response is an even mix across categories instead of being
    dominated by whichever tag OSM happens to have the most of in that bbox.
    """
    blocks = []
    for cfg in OSM_CATEGORIES.values():
        selectors = "".join(f'node["{k}"="{v}"][name]({bbox});' for k, v in cfg["tags"])
        blocks.append(f"({selectors});\nout body {per_category_limit};")
    return "[out:json][timeout:60];\n" + "\n".join(blocks)


def _classify_osm_element(tags: dict) -> str | None:
    """Map raw OSM tags to one of our OSM_CATEGORIES keys (first match wins)."""
    for category, cfg in OSM_CATEGORIES.items():
        for key, value in cfg["tags"]:
            if tags.get(key) == value:
                return category
    return None


def _compute_data_quality_score(venue: dict) -> float:
    """
    Replace the old fixed `0.3` with a score reflecting actual completeness,
    so downstream consumers (ranking, "needs enrichment" queues, etc.) can
    tell a thin OSM stub from a fully-fleshed listing — instead of every
    scraped row looking identically (and misleadingly) mediocre.

    Weighted toward fields that matter most for the product: images/rating
    drive user trust & conversion; address/price are needed to act on a
    recommendation at all; amenities/capacity round out the profile.
    """
    score = 0.1  # baseline: has a name + coordinates (guaranteed by caller)
    if venue.get("address"):
        score += 0.15
    if venue.get("amenities"):
        score += 0.15
    if venue.get("image_urls"):
        score += 0.2
    if venue.get("avg_rating") is not None:
        score += 0.15
    if venue.get("price_per_person") is not None:
        score += 0.15
    if venue.get("capacity_min") and venue.get("capacity_max"):
        score += 0.1
    return round(min(score, 1.0), 2)


# Google's 0–4 `price_level` enum carries no currency — translate it into a
# rough VND-per-person estimate calibrated to the VN F&B/events market. This
# is clearly an estimate (never presented to users as an exact figure), but
# it's far more useful than leaving `price_per_person` null for every venue.
_PRICE_LEVEL_TO_VND = {
    0: 50_000,
    1: 100_000,
    2: 250_000,
    3: 500_000,
    4: 1_000_000,
}


async def enrich_with_google_places(venue: dict) -> dict:
    """
    Best-effort enrichment of an OSM-sourced venue via the Google Places API:
    fills `address`, `avg_rating`, `review_count`, `price_per_person`, and
    `image_urls` — exactly the fields the MinIORaw inspection showed OSM
    almost never has (0% amenities/image coverage, every row stuck at the
    same fixed quality score).

    Silently returns the venue unchanged if no API key is configured, the
    place can't be matched, or any request errors out — enrichment is purely
    additive, never a hard dependency for the scraper to keep working.
    """
    api_key = settings.GOOGLE_PLACES_API_KEY
    if not api_key or not venue.get("name"):
        return venue

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            find_params = {
                "input": f"{venue['name']} {venue.get('city', '')}",
                "inputtype": "textquery",
                "fields": "place_id",
                "key": api_key,
            }
            if venue.get("latitude") and venue.get("longitude"):
                find_params["locationbias"] = f"point:{venue['latitude']},{venue['longitude']}"

            find_resp = await client.get(
                "https://maps.googleapis.com/maps/api/place/findplacefromtext/json",
                params=find_params,
            )
            candidates = find_resp.json().get("candidates", [])
            if not candidates:
                return venue
            place_id = candidates[0]["place_id"]

            details_resp = await client.get(
                "https://maps.googleapis.com/maps/api/place/details/json",
                params={
                    "place_id": place_id,
                    "fields": "formatted_address,rating,user_ratings_total,price_level,photo",
                    "key": api_key,
                },
            )
            result = details_resp.json().get("result", {})

        if result.get("formatted_address") and not venue.get("address"):
            venue["address"] = result["formatted_address"]
        if result.get("rating") is not None:
            venue["avg_rating"] = float(result["rating"])
        if result.get("user_ratings_total") is not None:
            venue["review_count"] = int(result["user_ratings_total"])
        if result.get("price_level") is not None:
            venue["price_per_person"] = _PRICE_LEVEL_TO_VND.get(result["price_level"])

        photos = result.get("photos", [])[:3]
        if photos:
            venue["image_urls"] = [
                "https://maps.googleapis.com/maps/api/place/photo"
                f"?maxwidth=800&photoreference={p['photo_reference']}&key={api_key}"
                for p in photos
                if p.get("photo_reference")
            ]

        venue.setdefault("data_sources", {})["google_place_id"] = place_id

    except Exception as e:
        print(f"⚠️  Places enrichment skipped for '{venue.get('name')}': {e}")

    return venue


# ─────────────────────────────────────────────────────────────────────────
# Free OSM tag mining — the actual fix for Issue #1
# ─────────────────────────────────────────────────────────────────────────
# Google Places turned out to be the wrong call: its $200/mo credit was
# discontinued (Google's March-2025 pricing change), so paying the one-time
# "prepayment" would only buy a ~90-day trial before every enrichment call
# starts costing real money indefinitely — not the durable "set up once,
# just keep ingesting" foundation we're building toward.
#
# These tags ARE present on a meaningful slice of OSM nodes, cost nothing,
# never expire, and never get rate-limited at our scale — a much better fit
# for a system meant to run unattended for years. `enrich_with_google_places`
# stays in the codebase but dormant (no-ops without an API key) in case a
# future, better-priced provider shows up; this is the path we lean on now.
_OSM_AMENITY_TAGS: dict[str, callable] = {
    "internet_access": lambda v: "wifi" if v not in ("no", "none") else None,
    "wheelchair": lambda v: "wheelchair_access" if v in ("yes", "limited", "designated") else None,
    "outdoor_seating": lambda v: "outdoor_seating" if v == "yes" else None,
    "air_conditioning": lambda v: "air_conditioning" if v == "yes" else None,
    "smoking": lambda v: "smoking_area" if v not in ("no", "none") else None,
}


def _extract_osm_amenities(tags: dict) -> list[str]:
    """Translate OSM facility tags into our `amenities` vocabulary — only
    facts OSM actually asserts, never guesses."""
    amenities = []
    for osm_key, mapper in _OSM_AMENITY_TAGS.items():
        value = tags.get(osm_key)
        if value:
            mapped = mapper(value)
            if mapped:
                amenities.append(mapped)
    if tags.get("amenity") == "parking" or tags.get("parking"):
        amenities.append("parking")
    cuisine = tags.get("cuisine")
    if cuisine:
        amenities.extend(f"cuisine:{c}" for c in cuisine.split(";")[:3] if c)
    return amenities


def _extract_osm_images(tags: dict) -> list[str]:
    """
    Some OSM nodes carry direct photo references — `image` (a raw URL) or
    `wikimedia_commons` (a Commons file/category we can resolve to a stable
    public URL via Wikimedia's redirect endpoint). Both are free, keyless,
    and not subject to the rate-limit/cost concerns Places had.
    """
    urls = []
    image = tags.get("image")
    if image and image.startswith("http"):
        urls.append(image)
    commons = tags.get("wikimedia_commons", "")
    if commons.startswith("File:"):
        filename = commons[len("File:"):]
        urls.append(f"https://commons.wikimedia.org/wiki/Special:FilePath/{filename}")
    return urls


async def scrape_osm_venues(city: str = "Ho Chi Minh City", limit: int = 200) -> list[dict]:
    """
    Pull venue data from OpenStreetMap Overpass API (100% FREE, no key needed),
    classify it into a balanced category mix, then optionally enrich each
    result via Google Places (only if GOOGLE_PLACES_API_KEY is configured).
    """
    # Map cities to their central bounding boxes to reduce query size and
    # avoid timeouts. Format: "south,west,north,east" (min_lat,min_lon,max_lat,max_lon).
    city_bboxes = {
        "ho chi minh city": "10.74,106.64,10.82,106.73",
        "hanoi": "20.99,105.78,21.06,105.88",
        "da nang": "16.02,108.16,16.09,108.26",
        "nha trang": "12.21,109.16,12.30,109.23",
        "phan thiet": "10.90,108.05,10.99,108.14",
        "vung tau": "10.32,107.06,10.40,107.14",
    }
    bbox = city_bboxes.get(city.lower(), "10.74,106.64,10.82,106.73")

    # Spread the per-city `limit` evenly across categories so no single tag
    # (e.g. "cafe") can crowd out the others — this is what fixes the 99%
    # cafe skew observed in Da Nang.
    per_category_limit = max(1, limit // len(OSM_CATEGORIES))
    query = _build_balanced_overpass_query(bbox, per_category_limit)

    overpass_urls = [
        "https://overpass-api.de/api/interpreter",
        "https://lz4.overpass-api.de/api/interpreter",
        "https://overpass.nchc.org.tw/api/interpreter",
    ]

    data = None
    async with httpx.AsyncClient(headers=HEADERS, timeout=80.0) as client:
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

        category = _classify_osm_element(tags)
        if category is None:
            continue
        cfg = OSM_CATEGORIES[category]
        cap_min, cap_max = cfg["capacity_range"]

        venue = {
            "name": name,
            "address": tags.get("addr:full", tags.get("addr:street", "")),
            "city": city,
            "latitude": element.get("lat"),
            "longitude": element.get("lon"),
            "venue_types": cfg["venue_types"],
            "suitable_activities": cfg["suitable_activities"],
            # Mined straight from OSM tags — free, keyless, and durable
            # (unlike Google Places, which would need ongoing payment once
            # its trial credit runs out). Only asserts what OSM itself
            # asserts; never fabricated.
            "amenities": _extract_osm_amenities(tags),
            "image_urls": _extract_osm_images(tags),
            # Structural inference from venue category — NOT fabricated data.
            # A "resort" is reliably bigger than a "cafe"; OSM just never
            # reports capacity directly, so this is the honest middle ground
            # between "always 10-100" and pretending we measured it.
            "capacity_min": cap_min,
            "capacity_max": cap_max,
            "data_sources": {
                "osm_id": str(element.get("id")),
                "osm_type": element.get("type"),
                "osm_category": category,
            },
        }

        # NOTE: Google Places enrichment (`enrich_with_google_places`) is
        # intentionally NOT called here. Google retired the recurring
        # $200/mo credit in 2025 — the "prepayment" only buys a ~90-day
        # trial, after which every enrichment call would be billed forever.
        # That's the opposite of "set it up once, then just keep ingesting."
        # The function stays in the codebase, dormant, in case a better-
        # priced provider appears later; for now we lean entirely on the
        # free OSM tag-mining above.

        venue["data_quality_score"] = _compute_data_quality_score(venue)
        venues.append(venue)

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
