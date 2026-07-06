"""
Foody Bulk Crawler
==================
Crawls Foody.vn category listing pages for a given city, extracts venue data
from the embedded ``var jsonData`` script block, and uploads the resulting
index to MinIO (raw/foody/) for later use by venue_scraper.py enrichment.

Usage (standalone CLI):
    python -m app.services.scraper.foody_bulk_crawler --city ho-chi-minh
    python -m app.services.scraper.foody_bulk_crawler --city ho-chi-minh --categories nha-hang,cafe --max-pages 50

Output stored in MinIO:
    raw/foody/<city>/<category>_<timestamp>.json   (per-category chunk)
    raw/foody/<city>/index_<timestamp>.json         (merged full index)
"""

import argparse
import asyncio
import json
import re
import time
from datetime import datetime, timezone
from typing import Any

import httpx

# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

FOODY_BASE = "https://www.foody.vn"

FOODY_GALLERY_API = (
    FOODY_BASE
    + "/__get/Gallery/ListRestaurantPicturesWithPaging"
    "?pageIndex={page}&pageSize={size}&restaurantId={rid}"
    "&predefineAlbumId=0&albumId=0&userId=0&orderAscByTime=1&isProfessional="
)

# Categories to crawl: slug → human label
FOODY_CATEGORIES: dict[str, str] = {
    "nha-hang": "restaurant",
    "cafe": "cafe",
    "khach-san": "hotel",
    "du-lich": "travel",
    "giai-tri": "entertainment",
    "dich-vu": "service",
    "dia-diem": "all",  # superset — crawl last to catch anything missed
}

FOODY_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

GALLERY_HEADERS = {
    **FOODY_HEADERS,
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
}

PAGE_DELAY = 1.5       # seconds between listing page requests
RETRY_DELAYS = [2, 5]  # seconds between retries on 5xx


# ─────────────────────────────────────────────────────────────────────────────
# HTML / JSON extraction helpers
# ─────────────────────────────────────────────────────────────────────────────

def _strip_resize(url: str | None) -> str:
    """Remove Foody/Shopee CDN resize suffix: ...@resize_ss180x180 → ..."""
    if not url:
        return ""
    return re.sub(r"@resize_[^?&#/]+", "", url)


def _ensure_https(url: str) -> str:
    """Ensure URL has https:// prefix."""
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("http"):
        return url
    return "https://down-vn.img.susercontent.com/" + url.lstrip("/")


def extract_jsondata(html: str) -> dict | None:
    """
    Extract ``var jsonData = { ... }`` embedded in Foody listing page HTML.
    Uses a brace-counting walk instead of regex to handle the ~1MB payload.
    Returns parsed dict, or None if not found / not parseable.
    """
    match = re.search(r"var\s+jsonData\s*=\s*(\{)", html)
    if not match:
        return None

    start = match.start(1)
    depth, i = 0, start
    in_str = escape = False

    while i < len(html):
        ch = html[i]
        if escape:
            escape = False
        elif ch == "\\" and in_str:
            escape = True
        elif ch == '"' and not escape:
            in_str = not in_str
        elif not in_str:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
        i += 1

    try:
        return json.loads(html[start : i + 1])
    except Exception:
        return None


def parse_search_items(jd: dict) -> list[dict]:
    """
    Extract the ``searchItems`` list from a parsed ``jsonData`` object.
    Each item becomes a normalised venue record with all available metadata.
    """
    items = jd.get("searchItems", [])
    results = []

    for item in items:
        if not isinstance(item, dict):
            continue

        rid = item.get("Id") or item.get("RestaurantId")
        name = item.get("Name") or ""
        if not rid or not name:
            continue

        # Image: PicturePath or PicturePathLarge (prefer large)
        pic = (
            item.get("PicturePathLarge")
            or item.get("PicturePath")
            or item.get("MobilePicturePath")
            or ""
        )
        # PicturePath can be a relative CDN path — normalise to full URL
        if pic and not pic.startswith("http"):
            pic = _ensure_https(pic)
        pic = _strip_resize(pic)

        # Rating: AvgRating or AvgRatingOriginal (Foody uses 10-point scale
        # for AvgRatingOriginal, so prefer AvgRating which is 5-point)
        avg_rating = item.get("AvgRating")
        if avg_rating is not None:
            try:
                avg_rating = round(float(avg_rating), 2)
            except (TypeError, ValueError):
                avg_rating = None

        # Categories: list of dicts with Name
        cats = [
            c.get("Name", "")
            for c in (item.get("Categories") or [])
            if isinstance(c, dict) and c.get("Name")
        ]

        results.append(
            {
                "foody_id": int(rid),
                "name": name,
                "slug": item.get("UrlRewriteName") or "",
                "address": (
                    item.get("Address")
                    or item.get("FullAddress")
                    or ""
                ),
                "district": item.get("District") or "",
                "city": item.get("City") or "",
                "latitude": item.get("Latitude"),
                "longitude": item.get("Longitude"),
                "avg_rating": avg_rating,
                "review_count": item.get("TotalReview") or 0,
                "picture_count": item.get("PictureCount") or item.get("TotalPictures") or 0,
                "picture_path": pic,          # avatar / main image (stripped of resize)
                "phone": item.get("Phone") or "",
                "categories": cats,
                "is_opening": item.get("IsOpening"),
                "has_booking": bool(item.get("HasBooking")),
                "has_delivery": bool(item.get("HasDelivery")),
                "crawled_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    return results


def _extract_total_pages(jd: dict) -> int:
    """Infer total number of listing pages from jsonData metadata."""
    total = jd.get("totalResult") or 0
    per_page = 12  # Foody always returns 12 per page
    if total <= 0:
        return 1
    return (total + per_page - 1) // per_page


# ─────────────────────────────────────────────────────────────────────────────
# HTTP helpers
# ─────────────────────────────────────────────────────────────────────────────

async def _fetch_html(
    client: httpx.AsyncClient,
    url: str,
    retries: int = 2,
) -> str | None:
    """Fetch a URL with simple retry on 5xx / network errors."""
    for attempt in range(retries + 1):
        try:
            resp = await client.get(url, timeout=30.0)
            if resp.status_code == 200:
                return resp.text
            if resp.status_code in (429, 503) and attempt < retries:
                wait = RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
                print(f"  [{resp.status_code}] Rate-limited, waiting {wait}s…")
                await asyncio.sleep(wait)
            else:
                print(f"  [WARN] {url} → {resp.status_code}")
                return None
        except Exception as exc:
            if attempt < retries:
                await asyncio.sleep(RETRY_DELAYS[0])
            else:
                print(f"  [ERR] {url}: {exc}")
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Core crawler
# ─────────────────────────────────────────────────────────────────────────────

async def crawl_category(
    city_slug: str,
    category_slug: str,
    max_pages: int = 500,
    existing_ids: set[int] | None = None,
    verbose: bool = True,
) -> list[dict]:
    """
    Crawl one Foody category listing (e.g. /ho-chi-minh/nha-hang) and return
    a list of venue records extracted from ``jsonData.searchItems``.

    Args:
        city_slug:      URL slug for the city, e.g. ``"ho-chi-minh"``
        category_slug:  URL slug for the category, e.g. ``"nha-hang"``
        max_pages:      Safety cap on pages to fetch (avoid runaway loops)
        existing_ids:   Set of foody_ids already in the index (skip dupes)
        verbose:        Print progress lines
    """
    base_url = f"{FOODY_BASE}/{city_slug}/{category_slug}"
    existing_ids = existing_ids or set()

    venues: list[dict] = []
    total_pages = max_pages  # updated after first page
    seen_in_category: set = set()  # tracks pagination progress within *this* category only

    async with httpx.AsyncClient(
        headers={**FOODY_HEADERS, "Referer": f"{FOODY_BASE}/{city_slug}"},
        follow_redirects=True,
    ) as client:
        for page in range(1, max_pages + 1):
            if page > total_pages:
                break

            url = base_url if page == 1 else f"{base_url}?page={page}"
            html = await _fetch_html(client, url)
            if not html:
                break

            jd = extract_jsondata(html)
            if not jd:
                if verbose:
                    print(f"  [page {page}] No jsonData found — stopping.")
                break

            # Update total pages from first response
            if page == 1:
                total_pages = min(_extract_total_pages(jd), max_pages)
                declared_total = jd.get("totalResult", 0)
                if verbose:
                    print(
                        f"  Category '{category_slug}': "
                        f"{declared_total} venues, {total_pages} pages to crawl"
                    )

            items = parse_search_items(jd)
            new = 0
            new_in_page = 0
            for item in items:
                if item["foody_id"] not in seen_in_category:
                    seen_in_category.add(item["foody_id"])
                    new_in_page += 1
                    if item["foody_id"] not in existing_ids:
                        existing_ids.add(item["foody_id"])
                        venues.append(item)
                        new += 1

            if verbose:
                print(
                    f"  [page {page}/{total_pages}] "
                    f"+{new} venues (total: {len(venues)})"
                )

            # Foody limits unauthenticated pagination to 5 pages (60 venues).
            # If a page returns 0 items not already seen within this category's
            # own pagination, we've hit the limit (cross-category duplicates
            # from `existing_ids` don't count as "no more pages").
            if new_in_page == 0 and page > 1:
                if verbose:
                    print(f"  [stop] Hit Foody pagination limit (no new venues).")
                break

            if page < total_pages:
                await asyncio.sleep(PAGE_DELAY)

    return venues


async def build_foody_index(
    city_slug: str = "ho-chi-minh",
    categories: list[str] | None = None,
    max_pages: int = 500,
    verbose: bool = True,
) -> dict[str, dict]:
    """
    Crawl all requested categories and merge into a single index dict keyed
    by ``foody_id`` (as string for JSON serialisation).
    """
    categories = categories or list(FOODY_CATEGORIES.keys())
    index: dict[str, dict] = {}
    seen_ids: set[int] = set()

    for cat_slug in categories:
        if verbose:
            label = FOODY_CATEGORIES.get(cat_slug, cat_slug)
            print(f"\n[Crawling] {city_slug}/{cat_slug} ({label})")

        venues = await crawl_category(
            city_slug=city_slug,
            category_slug=cat_slug,
            max_pages=max_pages,
            existing_ids=seen_ids,
            verbose=verbose,
        )

        for v in venues:
            fid = str(v["foody_id"])
            index[fid] = v

        if verbose:
            print(f"  Done. Index size: {len(index)}")

    return index


# ─────────────────────────────────────────────────────────────────────────────
# MinIO upload
# ─────────────────────────────────────────────────────────────────────────────

async def upload_foody_index(
    index: dict[str, dict],
    city_slug: str,
    timestamp: str | None = None,
) -> str:
    """
    Upload the merged index JSON to MinIO under ``raw/foody/<city>/``.
    Uses the same ``upload_raw_data`` helper as the OSM scraper (source="foody").
    Returns the MinIO URL.
    """
    from app.services.storage import upload_raw_data, ensure_bucket
    from app.core.config import get_settings

    settings = get_settings()
    ts = timestamp or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"{city_slug}/index_{ts}.json"

    await ensure_bucket(settings.S3_BUCKET_RAW)
    url = await upload_raw_data(index, source="foody", filename=filename)
    return url


async def download_foody_index(
    city_slug: str,
    filename: str | None = None,
) -> dict[str, dict] | None:
    """
    Download the most recent (or specified) Foody index from MinIO.
    Filename format: ``<city_slug>/index_<timestamp>.json``
    Returns the index dict, or None if no index is found.
    """
    from app.services.storage import download_file
    from app.core.config import get_settings

    settings = get_settings()
    import aioboto3
    from botocore.config import Config

    _session = aioboto3.Session(
        aws_access_key_id=settings.S3_ACCESS_KEY,
        aws_secret_access_key=settings.S3_SECRET_KEY,
        region_name=settings.S3_REGION,
    )

    prefix = f"raw/foody/{city_slug}/"
    try:
        async with _session.client(
            "s3",
            endpoint_url=settings.S3_ENDPOINT_URL,
            config=Config(signature_version="s3v4"),
        ) as s3:
            if filename:
                key = f"raw/foody/{filename}"
            else:
                # List objects and pick the most recent index
                resp = await s3.list_objects_v2(
                    Bucket=settings.S3_BUCKET_RAW,
                    Prefix=prefix,
                )
                objects = resp.get("Contents", [])
                # Only index files (not per-category chunks)
                index_keys = [
                    o["Key"]
                    for o in objects
                    if "/index_" in o["Key"]
                ]
                if not index_keys:
                    return None
                key = sorted(index_keys)[-1]  # most recent by name (ISO timestamp)

            raw = await download_file(key, bucket=settings.S3_BUCKET_RAW)
            return json.loads(raw.decode("utf-8"))
    except Exception as e:
        print(f"[foody_bulk_crawler] Failed to download index: {e}")
        return None


# ─────────────────────────────────────────────────────────────────────────────
# CLI entry point
# ─────────────────────────────────────────────────────────────────────────────

async def _run_cli(args: argparse.Namespace) -> None:
    cities = [c.strip() for c in args.city.split(",")]
    cats = [c.strip() for c in args.categories.split(",")]
    
    print(f"Starting Foody bulk crawl for cities: {cities}")
    print(f"Categories: {cats}")
    print(f"Max pages per category: {args.max_pages}")

    import random
    import pathlib

    for i, city in enumerate(cities):
        print(f"\n{'='*50}\nCrawling city: {city}\n{'='*50}")
        index = await build_foody_index(
            city_slug=city,
            categories=cats,
            max_pages=args.max_pages,
            verbose=True,
        )

        print(f"\nTotal unique venues crawled in {city}: {len(index)}")

        if args.out:
            # If args.out is a directory, save as <city>.json in that directory
            out_path = pathlib.Path(args.out)
            if out_path.is_dir() or not out_path.suffix:
                out_path.mkdir(parents=True, exist_ok=True)
                file_path = out_path / f"{city}.json"
            else:
                # If they passed a specific file but there are multiple cities,
                # we need to append the city name to avoid overwriting.
                if len(cities) > 1:
                    file_path = out_path.with_name(f"{out_path.stem}_{city}{out_path.suffix}")
                else:
                    file_path = out_path

            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(
                json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(f"Saved local index: {file_path}")

        if args.upload:
            try:
                url = await upload_foody_index(index, city_slug=city)
                print(f"Uploaded index to MinIO: {url}")
            except Exception as e:
                print(f"[WARN] MinIO upload failed (run inside backend env): {e}")
                if not args.out:
                    fallback = pathlib.Path(f"foody_index_{city}.json")
                    fallback.write_text(
                        json.dumps(index, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    print(f"Saved fallback local index: {fallback}")

        # Random sleep between cities if there are more
        if i < len(cities) - 1:
            sleep_time = random.uniform(3.0, 8.0)
            print(f"Sleeping randomly for {sleep_time:.2f}s before next city...")
            await asyncio.sleep(sleep_time)


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Foody.vn bulk venue & image index crawler"
    )
    ap.add_argument(
        "--city",
        default="ho-chi-minh",
        help="Comma-separated city slugs (default: ho-chi-minh,vung-tau,binh-thuan)",
    )
    ap.add_argument(
        "--categories",
        default=",".join(FOODY_CATEGORIES.keys()),
        help=f"Comma-separated category slugs (default: {','.join(FOODY_CATEGORIES.keys())})",
    )
    ap.add_argument(
        "--max-pages",
        type=int,
        default=500,
        help="Max pages per category (default: 500)",
    )
    ap.add_argument(
        "--out",
        default=None,
        help="Local output path for index JSON (optional, e.g. data/foody_index.json)",
    )
    ap.add_argument(
        "--upload",
        action="store_true",
        default=True,
        help="Upload index to MinIO raw/foody/ (default: True)",
    )
    ap.add_argument(
        "--no-upload",
        dest="upload",
        action="store_false",
        help="Skip MinIO upload (local only)",
    )
    args = ap.parse_args()
    asyncio.run(_run_cli(args))


if __name__ == "__main__":
    main()
