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
import google.generativeai as genai

settings = get_settings()
if settings.GOOGLE_API_KEY:
    genai.configure(api_key=settings.GOOGLE_API_KEY)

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
        score += 0.10
    if venue.get("website"):
        score += 0.15
    # Do not count curated stock images as real images for quality scoring
    if venue.get("image_urls") and venue.get("data_sources", {}).get("img_source") != "curated_stock":
        score += 0.20
    # Do not count fallback default estimations as real ratings/prices
    if venue.get("avg_rating") is not None and not venue.get("data_sources", {}).get("fallback_default"):
        score += 0.15
    if venue.get("price_per_person") is not None and not venue.get("data_sources", {}).get("fallback_default"):
        score += 0.15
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


async def enrich_address_nominatim(venue: dict) -> dict:
    """
    Reverse-geocode lat/lon → formatted Vietnamese address via OSM Nominatim.

    100% free, no API key required. Only called when the venue has no address
    yet, to avoid burning quota on already-complete records.

    Rate-limit: Nominatim's policy is ≤ 1 req/sec with a valid User-Agent that
    identifies the application; the caller is responsible for throttling
    (asyncio.sleep(1) between batches).
    """
    if venue.get("address"):  # already has one — skip
        return venue
    lat = venue.get("latitude")
    lon = venue.get("longitude")
    if not lat or not lon:
        return venue

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={
                    "lat": lat,
                    "lon": lon,
                    "format": "json",
                    "accept-language": "vi",
                    "zoom": 18,          # building-level detail
                    "addressdetails": 1,
                },
                headers={"User-Agent": "BONDAI-venue-scraper/1.0 (bondai.vn)"},
            )
            resp.raise_for_status()
            data = resp.json()

        # Prefer the concise "display_name" (already in Vietnamese when
        # accept-language=vi); fall back to the raw address parts.
        display = data.get("display_name", "")
        if display:
            venue["address"] = display
            # Also capture district if missing, from the structured parts
            addr_parts = data.get("address", {})
            if not venue.get("district"):
                district = (
                    addr_parts.get("suburb")
                    or addr_parts.get("city_district")
                    or addr_parts.get("county")
                )
                if district:
                    venue["district"] = district

        venue.setdefault("data_sources", {})["nominatim"] = True

    except Exception as e:
        print(f"⚠️  Nominatim enrichment skipped for '{venue.get('name')}': {e}")

    return venue


async def search_wikimedia_image(venue_name: str, city: str = "") -> str | None:
    """
    Look up a representative thumbnail from Wikipedia/Wikimedia Commons using
    the free, keyless Wikipedia API.

    Works best for well-known venues (chain hotels, famous restaurants, parks).
    Returns None if no match is found — never raises.
    """
    query = f"{venue_name} {city}".strip()
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "format": "json",
                    "generator": "search",
                    "gsrsearch": query,
                    "gsrlimit": 1,
                    "prop": "pageimages",
                    "piprop": "thumbnail|original",
                    "pithumbsize": 800,
                },
                headers={"User-Agent": "BONDAI-venue-scraper/1.0 (bondai.vn)"},
            )
            resp.raise_for_status()
            pages = resp.json().get("query", {}).get("pages", {})
            for page in pages.values():
                # Prefer the full original over the thumbnail when available
                original = page.get("original", {}).get("source")
                thumb = page.get("thumbnail", {}).get("source")
                url = original or thumb
                if url:
                    return url
    except Exception:
        pass
    return None


async def enrich_with_goong(venue: dict) -> dict:
    """
    Enrich an OSM venue with data from Goong Maps API (Vietnamese-first mapping
    service). Free tier: 10,000 requests/month — more than enough for a full
    city seed run.

    Fills: formatted address (Vietnamese), avg_rating (if available).
    Silently skips if GOONG_API_KEY is not configured or the place isn't found.

    Register at: https://account.goong.io/
    """
    api_key = settings.GOONG_API_KEY
    if not api_key or not venue.get("name"):
        return venue

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            # Step 1: AutoComplete to get a Goong place_id
            location_bias = ""
            if venue.get("latitude") and venue.get("longitude"):
                location_bias = f"{venue['latitude']},{venue['longitude']}"

            ac_params = {
                "api_key": api_key,
                "input": f"{venue['name']} {venue.get('city', '')}",
            }
            if location_bias:
                ac_params["location"] = location_bias

            ac_resp = await client.get(
                "https://rsapi.goong.io/Place/AutoComplete",
                params=ac_params,
            )
            ac_resp.raise_for_status()
            predictions = ac_resp.json().get("predictions", [])
            if not predictions:
                return venue
            place_id = predictions[0]["place_id"]

            # Step 2: Place Detail
            detail_resp = await client.get(
                "https://rsapi.goong.io/Place/Detail",
                params={"api_key": api_key, "place_id": place_id},
            )
            detail_resp.raise_for_status()
            result = detail_resp.json().get("result", {})

        if result.get("formatted_address") and not venue.get("address"):
            venue["address"] = result["formatted_address"]
        # Goong returns rating on some premium listings
        if result.get("rating") is not None and venue.get("avg_rating") is None:
            venue["avg_rating"] = float(result["rating"])
        if result.get("user_ratings_total") is not None and not venue.get("review_count"):
            venue["review_count"] = int(result["user_ratings_total"])

        venue.setdefault("data_sources", {})["goong_place_id"] = place_id

    except Exception as e:
        print(f"⚠️  Goong enrichment skipped for '{venue.get('name')}': {e}")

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


def _extract_osm_rating_price(tags: dict) -> tuple[float | None, int | None]:
    """Extract stars and price level from OSM tags if present."""
    rating = None
    price = None
    
    stars = tags.get("stars")
    if stars:
        try:
            rating = float(stars)
            if not (1.0 <= rating <= 5.0):
                rating = None
        except ValueError:
            pass
            
    price_lvl = tags.get("price_level")
    if price_lvl:
        try:
            lvl = int(price_lvl)
            if lvl in _PRICE_LEVEL_TO_VND:
                price = _PRICE_LEVEL_TO_VND[lvl]
        except ValueError:
            pass
            
    return rating, price



async def scrape_og_image(website_url: str) -> str | None:
    """
    Fetch the venue's own website and extract its `og:image` meta tag.

    100% free, no key needed. Works best when OSM has a `website` tag.
    The og:image is chosen by the venue owner so it tends to be the
    highest-quality, most representative photo available.
    Returns None if the URL is blank, unreachable, or has no og:image tag.
    """
    if not website_url or not website_url.startswith("http"):
        return None
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=4.0,
                                     follow_redirects=True) as client:
            resp = await client.get(website_url)
            if resp.status_code != 200:
                return None
        soup = BeautifulSoup(resp.text, "lxml")
        # Try standard og:image first, then twitter:image as fallback
        for attr_name in ("og:image", "twitter:image"):
            tag = soup.find("meta", property=attr_name) or soup.find(
                "meta", attrs={"name": attr_name}
            )
            if tag and tag.get("content", "").startswith("http"):
                return tag["content"]
    except Exception:
        pass
    return None


async def search_mapillary_image(lat: float, lon: float) -> str | None:
    """
    Fetch the nearest street-level photo from Mapillary by GPS coordinates.

    Mapillary (owned by Meta) provides a fully free developer API — just
    register at https://www.mapillary.com/dashboard/developers to get a
    Client Token (starts with MLY|...).

    The API searches within `radius` metres of the given point and returns
    the thumbnail URL of the closest image. Returns None if no image is
    found nearby or if the token is not configured.
    """
    token = settings.MAPILLARY_ACCESS_TOKEN
    if not token or not lat or not lon:
        return None
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://graph.mapillary.com/images",
                params={
                    "access_token": token,
                    "fields": "id,thumb_2048_url,thumb_1024_url,thumb_256_url",
                    "lat": lat,
                    "lng": lon,
                    "radius": 50,   # metres — tight radius keeps results relevant
                    "limit": 1,
                },
            )
            resp.raise_for_status()
            images = resp.json().get("data", [])
            if images:
                img = images[0]
                # Prefer highest resolution available
                return (
                    img.get("thumb_2048_url")
                    or img.get("thumb_1024_url")
                    or img.get("thumb_256_url")
                )
    except Exception as e:
        print(f"⚠️  Mapillary lookup failed for ({lat},{lon}): {e}")
    return None


CURATED_STOCK_IMAGES = {
    "restaurant": [
        "https://images.unsplash.com/photo-1517248135467-4c7edcad34c4?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1552566626-52f8b828add9?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1555396273-367ea4eb4db5?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1544025162-d76694265947?auto=format&fit=crop&w=1000&q=80"
    ],
    "cafe": [
        "https://images.unsplash.com/photo-1554118811-1e0d58224f24?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1498804103079-a6351b050096?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1501339847302-ac426a4a7cbb?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1495474472287-4d71bcdd2085?auto=format&fit=crop&w=1000&q=80"
    ],
    "hotel": [
        "https://images.unsplash.com/photo-1566073771259-6a8506099945?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1582719508461-905c673771fd?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1540541338287-41700207dee6?auto=format&fit=crop&w=1000&q=80"
    ],
    "resort": [
        "https://images.unsplash.com/photo-1540553016722-983e48a2cd10?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1571003123894-1f0594d2b5d9?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1439066615861-d1af74d74000?auto=format&fit=crop&w=1000&q=80"
    ],
    "homestay": [
        "https://images.unsplash.com/photo-1520250497591-112f2f40a3f4?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1584132967334-10e028bd69f7?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1499793983690-e29da59ef1c2?auto=format&fit=crop&w=1000&q=80"
    ],
    "conference": [
        "https://images.unsplash.com/photo-1511578314322-379afb476865?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1524178232363-1fb2b075b655?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1431540015161-0bf868a2d407?auto=format&fit=crop&w=1000&q=80"
    ],
    "outdoor": [
        "https://images.unsplash.com/photo-1507525428034-b723cf961d3e?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1441974231531-c6227db76b6e?auto=format&fit=crop&w=1000&q=80",
        "https://images.unsplash.com/photo-1533105079780-92b9be482077?auto=format&fit=crop&w=1000&q=80"
    ]
}


def _get_curated_fallback_image(venue_name: str, category: str) -> str:
    """Return a deterministic curated Unsplash stock image based on venue name and category."""
    images = CURATED_STOCK_IMAGES.get(category, CURATED_STOCK_IMAGES["restaurant"])
    # Simple deterministic hash
    h = sum(ord(c) for c in venue_name)
    return images[h % len(images)]

def _apply_category_fallbacks(venues: list[dict]) -> list[dict]:
    """
    Apply local heuristic-based estimation for missing ratings and prices.
    Uses category defaults, keyword heuristics, and deterministically varies values
    to avoid duplicates and provide realistic estimates.
    """
    defaults = {
        "restaurant": {"rating": 4.1, "price": 150_000},
        "cafe": {"rating": 4.2, "price": 45_000},
        "hotel": {"rating": 4.0, "price": 400_000},
        "homestay": {"rating": 4.2, "price": 250_000},
        "resort": {"rating": 4.5, "price": 1_200_000},
        "conference": {"rating": 4.1, "price": 350_000},
        "outdoor": {"rating": 4.3, "price": 0},
    }
    
    for v in venues:
        cat = "restaurant"
        if v.get("data_sources", {}).get("osm_category"):
            cat = v["data_sources"]["osm_category"]
        elif v.get("venue_types"):
            for vt in v["venue_types"]:
                if vt in defaults:
                    cat = vt
                    break
                    
        cfg = defaults.get(cat, {"rating": 4.0, "price": 100_000})
        base_rating = cfg["rating"]
        base_price = cfg["price"]
        
        name = v.get("name", "")
        name_lower = name.lower()
        
        # 1. Price/rating heuristics based on keywords in name
        if cat in ("restaurant", "cafe"):
            if any(w in name_lower for w in ("starbucks", "highlands", "phúc long", "phuclong", "runam", "the coffee house", "gong cha", "koi", "steak", "bbq", "buffet", "sushi", "shabu", "seafood", "hải sản", "nhà hàng", "restaurant")):
                base_price = int(base_price * 1.5)
                base_rating = min(4.8, base_rating + 0.2)
            elif any(w in name_lower for w in ("bình dân", "quán ăn", "cơm tấm", "bánh mì", "hủ tiếu", "phở", "quán cóc", "vỉa hè", "trà chanh", "trà sữa nhà làm", "sinh tố", "ăn vặt")):
                base_price = max(15_000, int(base_price * 0.4))
                base_rating = max(3.5, base_rating - 0.2)
                
        elif cat in ("hotel", "homestay", "resort"):
            if any(w in name_lower for w in ("5 star", "luxury", "spa", "resort", "palace", "grand", "villa", "sheraton", "intercontinental", "marriott", "vinpearl")):
                base_price = int(base_price * 2.0)
                base_rating = min(4.9, base_rating + 0.3)
            elif any(w in name_lower for w in ("nhà nghỉ", "motel", "guesthouse", "guest house", "bụi", "phượt", "dorm", "hostel")):
                base_price = max(80_000, int(base_price * 0.5))
                base_rating = max(3.5, base_rating - 0.2)
                
        # 2. Add deterministic variety based on name length
        modifier = (len(name) % 5) - 2 # -2, -1, 0, 1, 2
        
        if cat != "outdoor":
            est_rating = round(min(5.0, max(1.0, base_rating + (modifier * 0.1))), 1)
            est_price = int(base_price * (1.0 + (modifier * 0.07)))
            est_price = round(est_price / 5000) * 5000
        else:
            est_rating = base_rating
            est_price = 0
            
        if v.get("avg_rating") is None:
            v["avg_rating"] = est_rating
            v.setdefault("data_sources", {})["fallback_default"] = True
        if v.get("price_per_person") is None:
            v["price_per_person"] = est_price
            v.setdefault("data_sources", {})["fallback_default"] = True
            
    return venues


def _enrich_batch_with_gemini_sync(prompt: str) -> str:
    """Synchronous Gemini generation call."""
    model = genai.GenerativeModel(
        model_name=settings.GEMINI_MODEL,
        generation_config={"response_mime_type": "application/json"}
    )
    response = model.generate_content(prompt)
    return response.text


async def _enrich_batch_with_gemini(prompt: str) -> str:
    """Call Gemini API using a thread pool to avoid blocking the event loop."""
    return await asyncio.to_thread(_enrich_batch_with_gemini_sync, prompt)


async def enrich_batch_with_ai(venues: list[dict]) -> list[dict]:
    """
    Enrich a batch of venues with avg_rating, price_per_person, website and suggested_image_url
    using Gemini API (primary) or Groq Llama API (secondary fallback).
    Uses category-based fallbacks if both APIs fail or are disabled.
    """
    if not settings.ENABLE_AI_ENRICHMENT:
        return _apply_category_fallbacks(venues)

    prompt_venues = []
    for v in venues:
        prompt_venues.append({
            "id": v.get("name") + "||" + v.get("address", ""),
            "name": v.get("name"),
            "address": v.get("address"),
            "city": v.get("city"),
            "venue_types": v.get("venue_types", []),
        })

    prompt = f"""
You are an expert Vietnamese local guide and venue database assistant.
For the following list of venues in Vietnam, provide your best estimate or real data for:
1. `avg_rating`: The average rating (float between 1.0 and 5.0). If you have no knowledge, default to a realistic rating for that type of venue (e.g. 4.0-4.5 for decent cafes/restaurants).
2. `price_per_person`: The estimated average price per person in VND (integer). For cafes, this is typically 30,000 - 80,000. For mid-range restaurants, 100,000 - 300,000. For fine dining, 500,000+. For hotels/homestays, estimate the typical cost per person per night (e.g. room price divided by 2, around 200,000 - 1,000,000 VND). For public parks/beaches, it is 0.
3. `website`: A valid URL of the venue's official website or official Facebook page/Instagram if you know it. If not, return null.
4. `suggested_image_url`: If you know a specific real, working image URL of this venue, return it. Otherwise, return null.

Input venues:
{json.dumps(prompt_venues, ensure_ascii=False, indent=2)}

Return a JSON array of objects, each containing:
- `id`: The exact ID string passed in the input.
- `avg_rating`: float
- `price_per_person`: int
- `website`: string or null
- `suggested_image_url`: string or null

Return ONLY the raw JSON array.
"""

    content = None
    engine_used = None

    # --- 1. Try Gemini API ---
    if settings.GOOGLE_API_KEY:
        try:
            print("  🤖 Calling Gemini API for batch enrichment...")
            content = await _enrich_batch_with_gemini(prompt)
            engine_used = "gemini_ai"
        except Exception as e:
            print(f"⚠️  Gemini enrichment failed: {e}. Trying Groq fallback...")

    # --- 2. Try Groq API as secondary fallback ---
    if content is None and settings.GROQ_API_KEY:
        try:
            print("  🤖 Calling Groq API for batch enrichment...")
            headers = {
                "Authorization": f"Bearer {settings.GROQ_API_KEY}",
                "Content-Type": "application/json"
            }
            payload = {
                "model": settings.GROQ_MODEL or "llama-3.1-8b-instant",
                "messages": [
                    {"role": "user", "content": prompt}
                ],
                "temperature": 0.1,
                "response_format": {"type": "json_object"}
            }
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers=headers,
                    json=payload
                )
                if resp.status_code == 200:
                    resp_data = resp.json()
                    content = resp_data["choices"][0]["message"]["content"]
                    engine_used = "groq_ai"
                else:
                    print(f"⚠️  Groq API error ({resp.status_code})")
        except Exception as e:
            print(f"⚠️  Groq enrichment failed: {e}.")

    # --- 3. Parse and Apply Results ---
    if content is not None:
        try:
            results_data = json.loads(content)
            results = []
            if isinstance(results_data, dict):
                for val in results_data.values():
                    if isinstance(val, list):
                        results = val
                        break
                else:
                    results = results_data.get("venues", [])
            elif isinstance(results_data, list):
                results = results_data
                
            result_map = {item["id"]: item for item in results if "id" in item}
            
            for v in venues:
                vid = v.get("name") + "||" + v.get("address", "")
                res = result_map.get(vid)
                if res:
                    if v.get("avg_rating") is None and res.get("avg_rating") is not None:
                        v["avg_rating"] = float(res["avg_rating"])
                    if v.get("price_per_person") is None and res.get("price_per_person") is not None:
                        v["price_per_person"] = int(res["price_per_person"])
                    
                    # Store website if AI found one
                    if res.get("website") and not v.get("website"):
                        v["website"] = res["website"]
                        # Try to scrape og:image from this website
                        if not v.get("image_urls"):
                            try:
                                img = await scrape_og_image(v["website"])
                                if img:
                                    v["image_urls"] = [img]
                                    v.setdefault("data_sources", {})["img_source"] = "og:image"
                            except Exception:
                                pass
                    
                    # Store suggested image if AI found one and we still have no images
                    if not v.get("image_urls") and res.get("suggested_image_url"):
                        v["image_urls"] = [res["suggested_image_url"]]
                        v.setdefault("data_sources", {})["img_source"] = "ai_suggested"
                    
                    v.setdefault("data_sources", {})[engine_used] = True
        except Exception as e:
            print(f"⚠️  Error parsing AI response: {e}. Falling back to default values.")

    # Apply category fallbacks for any values still missing
    return _apply_category_fallbacks(venues)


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
        osm_rating, osm_price = _extract_osm_rating_price(tags)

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
            "avg_rating": osm_rating,
            "price_per_person": osm_price,
            # Structural inference from venue category — NOT fabricated data.
            # A "resort" is reliably bigger than a "cafe"; OSM just never
            # reports capacity directly, so this is the honest middle ground
            # between "always 10-100" and pretending we measured it.
            "capacity_min": cap_min,
            "capacity_max": cap_max,
            # Capture website for og:image scraping in the enrichment pass below
            "website": tags.get("website", ""),
            "data_sources": {
                "osm_id": str(element.get("id")),
                "osm_type": element.get("type"),
                "osm_category": category,
            },
        }
        if osm_rating is not None:
            venue["data_sources"]["osm_rating"] = True
        if osm_price is not None:
            venue["data_sources"]["osm_price"] = True

        venues.append(venue)

    # ── Post-fetch enrichment (all free / keyless unless noted) ──────────────
    # Run in small batches to stay within rate limits:
    #   • Nominatim: ≤ 1 req/sec (OSM policy)
    #   • Wikimedia API: generous, but we cap at 1 req/2 sec to be polite
    #   • Goong: 10,000 req/month free tier — effectively unlimited for seeds
    # Each enricher is best-effort: errors are logged and the venue is kept.
    NOMINATIM_BATCH = 1     # sequential — Nominatim strictly 1 req/sec
    WIKIMEDIA_BATCH = 5     # slightly relaxed
    GOONG_BATCH = 10        # Goong is more permissive

    print(f"Enriching {len(venues)} venues with Nominatim geocoding...")
    for i, venue in enumerate(venues):
        if not venue.get("address"):
            venues[i] = await enrich_address_nominatim(venue)
            await asyncio.sleep(1.0)   # respect the 1 req/sec policy

    # ── Image enrichment — chain of free sources, first hit wins ────────────
    # Order: OSM website og:image (highest quality) → Wikimedia Commons →
    #        Mapillary street-level (needs token) → DuckDuckGo fallback.
    # Each pass only runs for venues that still have no images.
    img_count_before = sum(1 for v in venues if v.get("image_urls"))

    print("[img 1/4] Scraping og:image from OSM website tags...")
    for i, venue in enumerate(venues):
        if not venue.get("image_urls") and venue.get("website"):
            img = await scrape_og_image(venue["website"])
            if img:
                venues[i]["image_urls"] = [img]
                venues[i].setdefault("data_sources", {})["img_source"] = "og:image"
        if (i + 1) % 5 == 0:
            await asyncio.sleep(0.3)

    print("[img 2/4] Enriching venues with Wikimedia Commons images...")
    for i, venue in enumerate(venues):
        if not venue.get("image_urls"):
            img = await search_wikimedia_image(venue["name"], city)
            if img:
                venues[i]["image_urls"] = [img]
                venues[i].setdefault("data_sources", {})["img_source"] = "wikimedia"
        if (i + 1) % WIKIMEDIA_BATCH == 0:
            await asyncio.sleep(0.5)

    if settings.MAPILLARY_ACCESS_TOKEN:
        print("[img 3/4] Enriching venues with Mapillary street-level images...")
        for i, venue in enumerate(venues):
            if not venue.get("image_urls"):
                img = await search_mapillary_image(
                    venue.get("latitude"), venue.get("longitude")
                )
                if img:
                    venues[i]["image_urls"] = [img]
                    venues[i].setdefault("data_sources", {})["img_source"] = "mapillary"
            if (i + 1) % 10 == 0:
                await asyncio.sleep(0.2)
    else:
        print("[img 3/4] Mapillary — SKIPPED (set MAPILLARY_ACCESS_TOKEN in .env to enable).")



    img_count_after = sum(1 for v in venues if v.get("image_urls"))
    print(f"Images: {img_count_before} → {img_count_after} venues (+{img_count_after - img_count_before})")

    if settings.GOONG_API_KEY:
        print("Enriching venues with Goong Maps data...")
        for i, venue in enumerate(venues):
            venues[i] = await enrich_with_goong(venue)
            if (i + 1) % GOONG_BATCH == 0:
                await asyncio.sleep(0.2)
    else:
        print("INFO: GOONG_API_KEY not set — skipping Goong enrichment (set in .env to enable).")

    # ── AI Rating and Price Enrichment ──
    if settings.ENABLE_AI_ENRICHMENT:
        ai_targets = [v for v in venues if v.get("avg_rating") is None or v.get("price_per_person") is None]
        if ai_targets:
            print(f"Enriching {len(ai_targets)} venues with AI ratings and prices...")
            batch_size = 15
            for start_idx in range(0, len(ai_targets), batch_size):
                batch = ai_targets[start_idx:start_idx + batch_size]
                print(f"  Processing AI batch {start_idx // batch_size + 1} ({len(batch)} venues)...")
                await enrich_batch_with_ai(batch)
                if start_idx + batch_size < len(ai_targets):
                    await asyncio.sleep(2.0)
        else:
            print("All venues already have ratings and prices (no AI enrichment needed).")
    else:
        print("AI enrichment disabled — applying category defaults for missing ratings/prices...")
        _apply_category_fallbacks(venues)

    # Apply curated stock fallbacks for any venues still missing images
    still_missing = sum(1 for v in venues if not v.get("image_urls"))
    if still_missing > 0:
        print(f"Assigning curated fallback stock images to {still_missing} venues still without images...")
        for venue in venues:
            if not venue.get("image_urls"):
                cat = "restaurant"
                if venue.get("data_sources", {}).get("osm_category"):
                    cat = venue["data_sources"]["osm_category"]
                elif venue.get("venue_types"):
                    for vt in venue["venue_types"]:
                        if vt in CURATED_STOCK_IMAGES:
                            cat = vt
                            break
                venue["image_urls"] = [_get_curated_fallback_image(venue["name"], cat)]
                venue.setdefault("data_sources", {})["img_source"] = "curated_stock"

    # Re-compute quality scores after all enrichment passes are done
    for venue in venues:
        venue["data_quality_score"] = _compute_data_quality_score(venue)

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
