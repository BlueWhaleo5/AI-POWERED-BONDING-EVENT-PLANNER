"""
Migrate venue images from Google CDN → MinIO structured storage.

Two jobs in one script:
  1. DOWNLOAD: For venues with Google CDN image URLs (lh3.googleusercontent.com),
     download and re-upload to bondai-venues/images/google/{venue_id}/.
  2. FALLBACK: For venues with no images at all, assign the appropriate
     fallback URL from bondai-venues/images/fallbacks/{category}.jpg.

Usage:
    cd backend
    # Preview only — no changes
    venv\\Scripts\\python scripts\\migrate_venue_images.py --dry-run

    # Assign fallbacks only (fast, no network downloads)
    venv\\Scripts\\python scripts\\migrate_venue_images.py --fallbacks-only

    # Download + re-upload Google images for one city
    venv\\Scripts\\python scripts\\migrate_venue_images.py --city "Nha Trang"

    # Full migration (all cities)
    venv\\Scripts\\python scripts\\migrate_venue_images.py

Notes:
    - Already-migrated images are skipped (checks for localhost:9000 URL prefix).
    - Rate-limited to avoid hammering Google CDN: 2 req/sec per venue.
    - Max 5 images downloaded per venue.
    - Failed downloads are silently skipped (fallback assigned instead).
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import AsyncSessionLocal
from app.models.models import Venue
from app.services.storage import upload_venue_image, get_fallback_url

settings = get_settings()

GOOGLE_CDN_PREFIXES = (
    "https://lh3.googleusercontent.com",
    "https://lh5.googleusercontent.com",
    "https://gps-cs-s.googleusercontent.com",
    "https://streetviewpixels",
)
OUR_ORIGIN = settings.S3_PUBLIC_URL  # e.g. http://localhost:9000

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.google.com/maps",
    "Accept": "image/webp,image/apng,image/*,*/*;q=0.8",
}

MAX_IMAGES_PER_VENUE = 5
DOWNLOAD_DELAY = 0.5  # seconds between downloads
BATCH_SIZE = 30       # venues per batch before a small pause


def _is_google_cdn(url: str) -> bool:
    return any(url.startswith(p) for p in GOOGLE_CDN_PREFIXES)


def _is_already_ours(url: str) -> bool:
    return url.startswith(OUR_ORIGIN)


def _needs_migration(venue: Venue) -> bool:
    """True if any image URL is still a Google CDN link."""
    return any(_is_google_cdn(u) for u in (venue.image_urls or []))


def _needs_fallback(venue: Venue) -> bool:
    """True if venue has no images at all."""
    return not venue.image_urls


async def download_image(client: httpx.AsyncClient, url: str) -> tuple[bytes, str] | None:
    """Download one image from URL. Returns (bytes, content_type) or None on failure."""
    try:
        resp = await client.get(url, timeout=10.0, follow_redirects=True)
        if resp.status_code == 200:
            ct = resp.headers.get("content-type", "image/jpeg").split(";")[0].strip()
            return resp.content, ct
    except Exception:
        pass
    return None


async def migrate_venue_images(
    venue: Venue,
    client: httpx.AsyncClient,
    dry_run: bool = False,
) -> tuple[int, bool]:
    """
    For one venue:
      - Download Google CDN images → upload to images/google/{id}/
      - Keep already-migrated URLs untouched
      - Return (downloaded_count, fallback_assigned)
    """
    venue_id = str(venue.id)
    existing = venue.image_urls or []
    new_urls: list[str] = []
    downloaded = 0
    fallback_assigned = False

    for url in existing:
        if _is_already_ours(url):
            new_urls.append(url)  # already uploaded, keep as-is
        elif _is_google_cdn(url) and downloaded < MAX_IMAGES_PER_VENUE:
            if dry_run:
                new_urls.append(f"[WOULD_DOWNLOAD] {url[:80]}")
                downloaded += 1
                continue
            result = await download_image(client, url)
            if result:
                data, ct = result
                ext = "jpg" if "jpeg" in ct or "jpg" in ct else ct.split("/")[-1]
                filename = f"img{downloaded}.{ext}"
                new_url = await upload_venue_image(data, venue_id, filename, ct)
                new_urls.append(new_url)
                downloaded += 1
                await asyncio.sleep(DOWNLOAD_DELAY)
            # If download fails, skip this URL (don't keep dead Google CDN link)
        # else: skip non-Google, non-ours URLs

    # Assign fallback if venue ends up with no images
    if not new_urls:
        fallback_url = get_fallback_url(venue.venue_types or [])
        new_urls = [fallback_url]
        fallback_assigned = True

    if not dry_run:
        venue.image_urls = new_urls

    return downloaded, fallback_assigned


async def assign_fallbacks_only(
    city_filter: str | None,
    dry_run: bool,
) -> int:
    """Assign fallback images to venues that have no images at all."""
    assigned = 0
    async with AsyncSessionLocal() as db:
        stmt = select(Venue)
        if city_filter:
            stmt = stmt.where(Venue.city == city_filter)
        result = await db.execute(stmt)
        venues = result.scalars().all()

        for venue in venues:
            if _needs_fallback(venue):
                fallback = get_fallback_url(venue.venue_types or [])
                if not dry_run:
                    venue.image_urls = [fallback]
                assigned += 1
                if dry_run and assigned <= 5:
                    print(f"  [DRY] {venue.name[:40]:<40} → {fallback.split('/')[-1]}")

        if not dry_run and assigned > 0:
            await db.commit()

    return assigned


async def run_migration(
    city_filter: str | None,
    fallbacks_only: bool,
    dry_run: bool,
) -> None:
    async with AsyncSessionLocal() as db:
        stmt = select(Venue)
        if city_filter:
            stmt = stmt.where(Venue.city == city_filter)
        result = await db.execute(stmt)
        venues = result.scalars().all()

    total = len(venues)
    needs_download = [v for v in venues if _needs_migration(v)]
    needs_fb = [v for v in venues if _needs_fallback(v)]

    print(f"\n{'='*60}")
    print(f"Venues total          : {total}")
    print(f"Have Google CDN URLs  : {len(needs_download)}")
    print(f"Have no images at all : {len(needs_fb)}")
    print(f"Fallbacks-only mode   : {fallbacks_only}")
    print(f"Dry run               : {dry_run}")
    print("=" * 60)

    # ── Step 1: Assign fallbacks to venues with zero images ───────────────────
    print(f"\n[1/2] Assigning fallbacks to {len(needs_fb)} image-less venues...")
    fb_count = await assign_fallbacks_only(city_filter, dry_run)
    print(f"  → {fb_count} venues assigned fallback images")

    if fallbacks_only:
        print("\nFallbacks-only run complete.")
        return

    # ── Step 2: Download Google CDN images ────────────────────────────────────
    if not needs_download:
        print("\n[2/2] No venues with Google CDN images to migrate.")
        return

    print(f"\n[2/2] Downloading Google CDN images for {len(needs_download)} venues...")
    total_downloaded = 0
    total_fallback = 0
    skipped = 0

    async with AsyncSessionLocal() as db:
        async with httpx.AsyncClient(headers=HEADERS) as http_client:
            for i, venue in enumerate(needs_download):
                # Re-fetch venue in this session
                result = await db.execute(select(Venue).where(Venue.id == venue.id))
                v = result.scalar_one_or_none()
                if v is None:
                    skipped += 1
                    continue

                dl, fb = await migrate_venue_images(v, http_client, dry_run=dry_run)
                total_downloaded += dl
                if fb:
                    total_fallback += 1

                if (i + 1) % 10 == 0 or (i + 1) == len(needs_download):
                    print(
                        f"  [{i+1}/{len(needs_download)}] "
                        f"downloaded={total_downloaded}  fallbacks={total_fallback}",
                        flush=True,
                    )

                # Batch commit every BATCH_SIZE venues
                if not dry_run and (i + 1) % BATCH_SIZE == 0:
                    await db.commit()
                    await asyncio.sleep(1.0)  # small pause between batches

        if not dry_run:
            await db.commit()

    print(f"\n{'='*60}")
    print(f"  Images downloaded   : {total_downloaded}")
    print(f"  Fallbacks assigned  : {total_fallback + fb_count}")
    print(f"  Skipped             : {skipped}")
    print("=" * 60)
    print("✅ Image migration complete.")


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Migrate venue images: Google CDN → MinIO + assign fallbacks"
    )
    parser.add_argument("--city", default=None, help="Filter to one city (canonical name)")
    parser.add_argument("--fallbacks-only", action="store_true", help="Only assign fallbacks, skip downloads")
    parser.add_argument("--dry-run", action="store_true", help="Preview without any writes")
    args = parser.parse_args()

    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except AttributeError:
            pass

    await run_migration(
        city_filter=args.city,
        fallbacks_only=args.fallbacks_only,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    asyncio.run(main())
