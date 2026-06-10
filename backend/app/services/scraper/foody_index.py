"""
Foody Index Lookup
==================
Loads the pre-built Foody venue index (produced by foody_bulk_crawler.py)
and provides fuzzy venue matching + Gallery API image fetching.

Designed to be called from venue_scraper.py's enrichment pipeline:
    from app.services.scraper.foody_index import load_foody_index, match_venue, fetch_gallery_images

The index is cached in memory after the first load — no MinIO round-trip
on subsequent calls within the same process lifetime.
"""

from __future__ import annotations

import json
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

import httpx

# ─────────────────────────────────────────────────────────────────────────────
# In-memory index cache (module-level singleton)
# ─────────────────────────────────────────────────────────────────────────────

_FOODY_INDEX_CACHE: dict[str, dict] | None = None
_FOODY_INDEX_CITY: str | None = None

# Pre-built lookup table: normalized_name → list of foody records
# Built once when index is first loaded.
_FOODY_NAME_MAP: dict[str, list[dict]] = {}


# ─────────────────────────────────────────────────────────────────────────────
# Text normalisation helpers
# ─────────────────────────────────────────────────────────────────────────────

# Patterns that indicate a chain branch suffix — strip before matching so
# "Pizza 4P's - Lê Thánh Tôn" matches "Pizza 4P's" (OSM tends to omit branch)
_BRANCH_SUFFIX_RE = re.compile(
    r"\s*[-–—|]\s*(?:chi nhánh|branch|cơ sở|tầng|\d+).{0,60}$",
    re.IGNORECASE,
)

# Vietnamese address-like suffixes (quận/phường etc.) sometimes appended to names
_ADDR_SUFFIX_RE = re.compile(
    r"\s*[-–,]\s*(?:q\.|quận|quan|phường|phuong|huyện|tp\.?).{0,40}$",
    re.IGNORECASE,
)


def _remove_diacritics(text: str) -> str:
    """Convert Vietnamese text to ASCII by stripping diacritical marks."""
    nfd = unicodedata.normalize("NFD", text)
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn")


def _normalize_name(name: str) -> str:
    """
    Normalise a venue name for fuzzy comparison:
    1. Strip branch/address suffixes (e.g. "Pizza 4P's - Lê Thánh Tôn" → "Pizza 4P's")
    2. Remove diacritics (Vietnamese chars → ASCII approximation)
    3. Lowercase, collapse whitespace, strip punctuation
    """
    name = _BRANCH_SUFFIX_RE.sub("", name)
    name = _ADDR_SUFFIX_RE.sub("", name)
    name = _remove_diacritics(name)
    name = name.lower()
    name = re.sub(r"[^\w\s]", " ", name)   # replace punctuation with space
    name = re.sub(r"\s+", " ", name).strip()
    return name


def _geo_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Fast flat-earth approximation for small distances (< 50 km).
    Returns distance in metres.
    """
    import math

    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    return math.sqrt(dlat**2 + dlon**2) * 6_371_000


def _strip_resize(url: str | None) -> str:
    """Remove Foody CDN resize suffix."""
    if not url:
        return ""
    return re.sub(r"@resize_[^?&#/]+", "", url)


# ─────────────────────────────────────────────────────────────────────────────
# Index loading
# ─────────────────────────────────────────────────────────────────────────────

async def load_foody_index(
    city_slug: str = "ho-chi-minh",
    force_reload: bool = False,
    local_path: str | None = None,
) -> dict[str, dict] | None:
    """
    Load the Foody venue index for a city.
    Lookup priority:
      1. Explicit ``local_path`` if provided
      2. Auto-discovered local file at ``backend/data/foody/<city_slug>.json``
         (written by ``foody_bulk_crawler.py --out data/foody/<city>.json``)
      3. MinIO download (``raw/foody/<city_slug>/index_<ts>.json``)

    The result is cached in _FOODY_INDEX_CACHE so subsequent calls are free.
    Pass force_reload=True to invalidate the cache (e.g. after a new crawl).
    """
    global _FOODY_INDEX_CACHE, _FOODY_INDEX_CITY, _FOODY_NAME_MAP

    if (
        not force_reload
        and _FOODY_INDEX_CACHE is not None
        and _FOODY_INDEX_CITY == city_slug
    ):
        return _FOODY_INDEX_CACHE

    index: dict[str, dict] | None = None

    # ── 1. Explicit local path ────────────────────────────────────────────────
    if local_path:
        import pathlib

        p = pathlib.Path(local_path)
        if p.exists():
            try:
                index = json.loads(p.read_text(encoding="utf-8"))
                print(f"[foody_index] Loaded {len(index):,} venues from local file: {p}")
            except Exception as e:
                print(f"[foody_index] Failed to read local file {p}: {e}")

    # ── 2. Auto-discovered local file ─────────────────────────────────────────
    if index is None:
        import pathlib

        # Search relative to this file: ../../data/foody/<city>.json
        candidates = [
            pathlib.Path(__file__).parent.parent.parent.parent
            / "data" / "foody" / f"{city_slug}.json",
            pathlib.Path(__file__).parent.parent.parent.parent
            / "data" / "foody" / f"{city_slug}_index.json",
            # If the user ran the script from inside the scraper directory
            pathlib.Path(__file__).parent / "data" / "foody" / f"{city_slug}.json",
            # Also check CWD/data/foody/
            pathlib.Path("data") / "foody" / f"{city_slug}.json",
            pathlib.Path("backend") / "data" / "foody" / f"{city_slug}.json",
        ]
        for p in candidates:
            if p.exists():
                try:
                    index = json.loads(p.read_text(encoding="utf-8"))
                    print(
                        f"[foody_index] Loaded {len(index):,} venues "
                        f"from local file: {p}"
                    )
                    break
                except Exception as e:
                    print(f"[foody_index] Failed to read {p}: {e}")

    # ── 3. MinIO fallback ─────────────────────────────────────────────────────
    if index is None:
        try:
            from app.services.scraper.foody_bulk_crawler import download_foody_index

            index = await download_foody_index(city_slug=city_slug)
            if index:
                print(
                    f"[foody_index] Loaded {len(index):,} venues "
                    f"from MinIO for '{city_slug}'"
                )
        except Exception as e:
            print(f"[foody_index] MinIO download failed: {e}")

    if not index:
        print(
            f"[foody_index] No index found for '{city_slug}'. "
            "Run: python -m app.services.scraper.foody_bulk_crawler "
            f"--city {city_slug} --no-upload --out data/foody/{city_slug}.json"
        )
        return None

    _FOODY_INDEX_CACHE = index
    _FOODY_INDEX_CITY = city_slug

    # Build normalised name lookup table for fast matching
    _FOODY_NAME_MAP.clear()
    for record in index.values():
        key = _normalize_name(record.get("name", ""))
        if key:
            _FOODY_NAME_MAP.setdefault(key, []).append(record)

    print(
        f"[foody_index] Index ready: {len(index):,} venues, "
        f"{len(_FOODY_NAME_MAP):,} unique normalised names"
    )
    return _FOODY_INDEX_CACHE


# ─────────────────────────────────────────────────────────────────────────────
# Venue matching
# ─────────────────────────────────────────────────────────────────────────────

def match_venue(
    name: str,
    lat: float | None = None,
    lon: float | None = None,
    index: dict[str, dict] | None = None,
    name_threshold: float = 0.75,
    geo_radius_m: float = 300.0,
) -> dict | None:
    """
    Fuzzy-match a venue name against the Foody index.

    Matching strategy (in order):
    1. Exact normalised-name match (fastest path)
    2. Fuzzy SequenceMatcher on normalised names (threshold ≥ name_threshold)
    3. Geo verification: if BOTH records have coordinates AND they're > geo_radius_m
       apart, reject the match regardless of name similarity

    Args:
        name:             Venue name from OSM (or wherever)
        lat, lon:         GPS coordinates for geo verification (optional but recommended)
        index:            Foody index dict; falls back to cached _FOODY_INDEX_CACHE
        name_threshold:   Minimum fuzzy similarity score [0–1] to accept a match
        geo_radius_m:     Maximum allowed distance in metres for geo verification

    Returns:
        A Foody venue record dict, or None if no confident match found.
    """
    target = _FOODY_NAME_MAP if index is None else {
        _normalize_name(r.get("name", "")): [r]
        for r in index.values()
        if r.get("name")
    }

    if not target and _FOODY_NAME_MAP:
        target = _FOODY_NAME_MAP

    if not target:
        return None

    norm_query = _normalize_name(name)
    if not norm_query:
        return None

    # ── 1. Exact match ───────────────────────────────────────────────────────
    if norm_query in target:
        candidates = target[norm_query]
        best = _pick_best_geo(candidates, lat, lon, geo_radius_m)
        if best:
            return best

    # ── 2. Fuzzy match ───────────────────────────────────────────────────────
    best_score = 0.0
    best_record: dict | None = None

    for norm_key, records in target.items():
        score = SequenceMatcher(None, norm_query, norm_key).ratio()
        if score > best_score:
            # Quick geo pre-filter for performance: skip records whose geo
            # is already known to be very far away
            for rec in records:
                rlat, rlon = rec.get("latitude"), rec.get("longitude")
                if (
                    lat and lon and rlat and rlon
                    and _geo_distance_m(lat, lon, rlat, rlon) > geo_radius_m * 5
                ):
                    continue  # definitely wrong venue
                best_score = score
                best_record = rec

    if best_score < name_threshold or best_record is None:
        return None

    # ── 3. Final geo verification ─────────────────────────────────────────────
    rlat = best_record.get("latitude")
    rlon = best_record.get("longitude")
    if lat and lon and rlat and rlon:
        dist = _geo_distance_m(lat, lon, rlat, rlon)
        if dist > geo_radius_m:
            return None   # names match but venues are too far apart

    return best_record


def _pick_best_geo(
    candidates: list[dict],
    lat: float | None,
    lon: float | None,
    geo_radius_m: float,
) -> dict | None:
    """
    Among a list of candidates (same normalised name), pick the one
    closest to (lat, lon). If no coordinates available, return first.
    """
    if not candidates:
        return None
    if not lat or not lon:
        return candidates[0]

    closest: dict | None = None
    closest_dist = float("inf")

    for rec in candidates:
        rlat, rlon = rec.get("latitude"), rec.get("longitude")
        if rlat and rlon:
            dist = _geo_distance_m(lat, lon, rlat, rlon)
            if dist < closest_dist:
                closest_dist = dist
                closest = rec

    if closest and closest_dist <= geo_radius_m:
        return closest
    if not closest:
        return candidates[0]  # no geo info → return first
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Gallery API
# ─────────────────────────────────────────────────────────────────────────────

GALLERY_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": "https://www.foody.vn/ho-chi-minh/nha-hang",
}

GALLERY_API_URL = (
    "https://www.foody.vn/__get/Gallery/ListRestaurantPicturesWithPaging"
    "?pageIndex={page}&pageSize={size}&restaurantId={rid}"
    "&predefineAlbumId=0&albumId=0&userId=0&orderAscByTime=1&isProfessional="
)


async def fetch_gallery_images(
    foody_id: int,
    max_images: int = 5,
    page_size: int = 20,
) -> list[str]:
    """
    Call the Foody Gallery API to retrieve full-resolution image URLs for a
    specific restaurant.

    Only fetches page 1 (sufficient for enrichment — we take max_images best
    shots rather than downloading the entire album of thousands of photos).

    Returns a list of full-resolution CDN URLs (resize suffix stripped),
    or an empty list on any error.
    """
    url = GALLERY_API_URL.format(page=1, size=page_size, rid=foody_id)
    try:
        async with httpx.AsyncClient(headers=GALLERY_HEADERS, timeout=15.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()

        items = data.get("data", [])
        imgs: list[str] = []
        for item in items:
            for key in [
                "OriginalUrl",
                "OriginalImageUrl",
                "FullSizeImageUrl",
                "LargeImageUrl",
                "ImageUrl",
                "Url",
            ]:
                v = item.get(key)
                if v and isinstance(v, str) and "susercontent.com" in v:
                    imgs.append(_strip_resize(v))
                    break
            if len(imgs) >= max_images:
                break

        return imgs

    except Exception as e:
        print(f"[foody_index] Gallery API failed for id={foody_id}: {e}")
        return []


# ─────────────────────────────────────────────────────────────────────────────
# High-level helper: match + fetch images in one call
# ─────────────────────────────────────────────────────────────────────────────

GALLERY_THRESHOLD_PICTURES = 50  # only call Gallery API if venue has > N pictures


async def get_foody_images(
    name: str,
    lat: float | None = None,
    lon: float | None = None,
    max_images: int = 5,
) -> tuple[list[str], dict | None]:
    """
    Convenience wrapper: match venue → return Foody images.

    Returns:
        (image_urls, foody_record) — image_urls is empty if no match.
        foody_record is the matched Foody dict (for metadata like rating),
        or None if no match.

    Image source priority:
    1. If matched and picture_count > GALLERY_THRESHOLD_PICTURES:
       call Gallery API for full-res images.
    2. Otherwise: use picture_path (avatar thumbnail, strip @resize suffix).
    3. If picture_path is blank: call Gallery API anyway as last resort.
    """
    record = match_venue(name=name, lat=lat, lon=lon)
    if not record:
        return [], None

    pic_path = record.get("picture_path", "")
    pic_count = record.get("picture_count", 0)
    foody_id = record.get("foody_id")

    if foody_id and (pic_count > GALLERY_THRESHOLD_PICTURES or not pic_path):
        imgs = await fetch_gallery_images(foody_id=foody_id, max_images=max_images)
        return imgs, record

    if pic_path:
        return [pic_path], record

    return [], record
