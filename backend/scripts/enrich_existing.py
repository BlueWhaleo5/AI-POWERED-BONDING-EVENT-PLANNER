"""
Re-enrich existing MinIORaw JSON datasets without re-scraping OSM.

Usage:
    cd backend
    python scripts/enrich_existing.py                          # all 3 cities
    python scripts/enrich_existing.py --city hanoi             # one city
    python scripts/enrich_existing.py --dry-run                # preview stats only

What it does:
  1. Reads each JSON file in MinIORaw/
  2. Runs Nominatim reverse-geocoding for venues missing an address (free, keyless)
  3. Runs Wikimedia Commons image search for venues with no images (free, keyless)
  4. Runs Goong Maps enrichment if GOONG_API_KEY is set in backend/.env
  5. Re-computes data_quality_score for every venue
  6. Writes enriched data back to MinIORaw/ with a new timestamp suffix
  7. Optionally saves to the database (--save-db flag)

Rate limits respected:
  Nominatim : 1 req/sec   (OSM policy — sequential, no parallelism)
  Wikimedia : 1 req/2 sec (polite cap — they're generous but let's be nice)
  Goong     : 10 req/sec  (well within free-tier limits)
"""

import argparse
import asyncio
import json
import os
import sys
import httpx
from datetime import datetime, timezone
from pathlib import Path

# Make sure the backend package is importable from the scripts/ directory
ROOT = Path(__file__).resolve().parents[1]  # backend/
sys.path.insert(0, str(ROOT))

# We only need the enrichment functions and the quality scorer — no DB needed
# unless --save-db is passed.
from app.services.scraper.venue_scraper import (
    enrich_address_nominatim,
    enrich_with_goong,
    search_wikimedia_image,
    scrape_og_image,
    search_mapillary_image,
    _compute_data_quality_score,
    enrich_batch_with_ai,
    _apply_category_fallbacks,
    CURATED_STOCK_IMAGES,
    _get_curated_fallback_image,
    HEADERS,
)
from app.core.config import get_settings

settings = get_settings()

MINIO_RAW_DIR = ROOT.parent / "MinIORaw"


def _find_latest_file(city_key: str) -> Path | None:
    """Return the most recently created JSON file for a given city slug."""
    pattern = city_key.lower().replace(" ", "_")
    candidates = sorted(MINIO_RAW_DIR.glob(f"{pattern}_*.json"), reverse=True)
    return candidates[0] if candidates else None


async def enrich_dataset(venues: list[dict], city: str, dry_run: bool = False) -> list[dict]:
    """Run all enrichment passes over a list of venue dicts."""
    total = len(venues)
    missing_addr = sum(1 for v in venues if not v.get("address"))
    missing_imgs = sum(1 for v in venues if not v.get("image_urls"))
    baseline_score = sum(v.get("data_quality_score", 0) for v in venues) / total

    print(f"\n{'='*60}")
    print(f"City: {city}  |  Venues: {total}")
    print(f"  Missing address : {missing_addr} ({100*missing_addr//total}%)")
    print(f"  Missing images  : {missing_imgs} ({100*missing_imgs//total}%)")
    print(f"  Avg quality     : {baseline_score:.3f}")
    print(f"{'='*60}")

    if dry_run:
        print("[DRY RUN] Skipping enrichment — showing stats only.")
        return venues

    # ── Pass 1: Nominatim reverse geocoding ──────────────────────────────────
    print(f"\n[1/3] Nominatim geocoding ({missing_addr} venues without address)...")
    enriched_addr = 0
    for i, venue in enumerate(venues):
        if not venue.get("address"):
            venues[i] = await enrich_address_nominatim(venue)
            if venues[i].get("address"):
                enriched_addr += 1
            await asyncio.sleep(1.0)  # strict 1 req/sec
        if (i + 1) % 20 == 0:
            print(f"  ... {i+1}/{total} processed, {enriched_addr} addresses added so far")

    print(f"  ✅ Added addresses to {enriched_addr} venues")

    # -- Pass 2: Image chain (OSM og:image -> Wikimedia -> Mapillary -> DDG) -----
    print(f"\n[2/4] Image enrichment chain ({missing_imgs} venues without images)...")
    enriched_imgs = 0

    # 2a: OSM website og:image (only for venues that have a website field)
    print("  [2a] Scraping og:image from website tags...")
    venues_with_website = sum(1 for v in venues if v.get("website"))
    print(f"       {venues_with_website} venues have a website tag")
    for i, venue in enumerate(venues):
        if not venue.get("image_urls") and venue.get("website"):
            img = await scrape_og_image(venue["website"])
            if img:
                venues[i]["image_urls"] = [img]
                venues[i].setdefault("data_sources", {})["img_source"] = "og:image"
                enriched_imgs += 1
        if (i + 1) % 5 == 0:
            await asyncio.sleep(0.3)

    # 2b: Wikimedia Commons
    print("  [2b] Wikimedia Commons image search...")
    for i, venue in enumerate(venues):
        if not venue.get("image_urls"):
            img = await search_wikimedia_image(venue["name"], city)
            if img:
                venues[i]["image_urls"] = [img]
                venues[i].setdefault("data_sources", {})["img_source"] = "wikimedia"
                enriched_imgs += 1
        if (i + 1) % 5 == 0:
            await asyncio.sleep(0.5)

    # 2c: Mapillary street-level (if token configured)
    if settings.MAPILLARY_ACCESS_TOKEN:
        print("  [2c] Mapillary street-level images...")
        for i, venue in enumerate(venues):
            if not venue.get("image_urls"):
                img = await search_mapillary_image(
                    venue.get("latitude"), venue.get("longitude")
                )
                if img:
                    venues[i]["image_urls"] = [img]
                    venues[i].setdefault("data_sources", {})["img_source"] = "mapillary"
                    enriched_imgs += 1
            if (i + 1) % 10 == 0:
                await asyncio.sleep(0.2)
    else:
        print("  [2c] Mapillary -- SKIPPED (set MAPILLARY_ACCESS_TOKEN in .env)")



    print(f"  ✅ Added images to {enriched_imgs} venues")

    # -- Pass 3: Goong Maps (optional) -----------------------------------------
    enriched_goong = 0
    if settings.GOONG_API_KEY:
        print(f"\n[3/4] Goong Maps enrichment (all {total} venues)...")
        for i, venue in enumerate(venues):
            venues[i] = await enrich_with_goong(venue)
            if venues[i].get("data_sources", {}).get("goong_place_id"):
                enriched_goong += 1
            if (i + 1) % 10 == 0:
                await asyncio.sleep(0.2)
                print(f"  ... {i+1}/{total}")
        print(f"  ✅ Goong enriched {enriched_goong} venues")
    else:
        print("\n[3/4] Goong Maps -- SKIPPED (set GOONG_API_KEY in backend/.env to enable)")

    # -- Pass 4: AI Rating and Price Enrichment (optional) ─────────────────────
    enriched_ai = 0
    if settings.ENABLE_AI_ENRICHMENT:
        ai_targets = [v for v in venues if v.get("avg_rating") is None or v.get("price_per_person") is None]
        if ai_targets:
            print(f"\n[4/4] AI Rating & Price enrichment ({len(ai_targets)} venues)...")
            batch_size = 15
            for start_idx in range(0, len(ai_targets), batch_size):
                batch = ai_targets[start_idx:start_idx + batch_size]
                print(f"  Processing AI batch {start_idx // batch_size + 1} ({len(batch)} venues)...")
                await enrich_batch_with_ai(batch)
                
                for v in batch:
                    if v.get("data_sources", {}).get("groq_ai") or v.get("data_sources", {}).get("gemini_ai"):
                        enriched_ai += 1
                        
                if start_idx + batch_size < len(ai_targets):
                    await asyncio.sleep(4.5)  # 4.5s delay to stay within Gemini Free tier's 15 RPM
        else:
            print("\n[4/4] AI Enrichment -- SKIPPED (all venues already have rating and price)")
    else:
        print("\n[4/4] AI Enrichment -- SKIPPED (disabled in settings) — applying category defaults...")
        _apply_category_fallbacks(venues)

    # ── Curated Stock Image Fallback ──────────────────────────────────────────
    still_missing = sum(1 for v in venues if not v.get("image_urls"))
    if still_missing > 0:
        print(f"\nAssigning curated fallback stock images to {still_missing} venues still without images...")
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
                enriched_imgs += 1

    # ── Re-compute quality scores ─────────────────────────────────────────────
    for venue in venues:
        venue["data_quality_score"] = _compute_data_quality_score(venue)

    # Summary
    new_avg = sum(v.get("data_quality_score", 0) for v in venues) / total
    print(f"\n{'='*60}")
    print(f"  Avg quality  : {baseline_score:.3f} → {new_avg:.3f}  (+{new_avg-baseline_score:.3f})")
    print(f"  Addresses    : +{enriched_addr}")
    print(f"  Images       : +{enriched_imgs}")
    print(f"  Goong matches: {enriched_goong}")
    print(f"  AI enriched  : {enriched_ai}")
    print(f"{'='*60}")

    return venues


async def main():
    parser = argparse.ArgumentParser(description="Re-enrich MinIORaw venue datasets")
    parser.add_argument(
        "--city",
        default=None,
        help="City slug to enrich (e.g. 'hanoi', 'da_nang', 'ho_chi_minh_city'). Default: all.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print quality stats without making any API calls or writing files.",
    )
    parser.add_argument(
        "--save-db",
        action="store_true",
        help="After enrichment, upsert venues into PostgreSQL + re-index in Qdrant.",
    )
    args = parser.parse_args()

    if not MINIO_RAW_DIR.exists():
        print(f"❌  MinIORaw directory not found at: {MINIO_RAW_DIR}")
        sys.exit(1)

    # Collect files to process
    if args.city:
        slug = args.city.lower().replace(" ", "_").replace("-", "_")
        target = _find_latest_file(slug)
        files = [target] if target else []
        if not files:
            print(f"❌  No dataset found for city '{args.city}' in {MINIO_RAW_DIR}")
            sys.exit(1)
    else:
        files = sorted(MINIO_RAW_DIR.glob("*.json"))

    if not files:
        print(f"❌  No JSON files found in {MINIO_RAW_DIR}")
        sys.exit(1)

    print(f"Found {len(files)} dataset(s) to process:")
    for f in files:
        print(f"  • {f.name}")

    for json_path in files:
        # Derive city name from filename (e.g. "hanoi_20260608T090952Z.json" → "Hanoi")
        city_slug = json_path.stem.rsplit("_", 1)[0]   # strip timestamp
        city = city_slug.replace("_", " ").title()

        with open(json_path, encoding="utf-8") as fp:
            venues = json.load(fp)

        venues = await enrich_dataset(venues, city=city, dry_run=args.dry_run)

        if not args.dry_run:
            # Write enriched file with new timestamp
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            out_name = f"{city_slug}_enriched_{timestamp}.json"
            out_path = MINIO_RAW_DIR / out_name
            with open(out_path, "w", encoding="utf-8") as fp:
                json.dump(venues, fp, ensure_ascii=False, indent=2)
            print(f"\n💾  Saved enriched dataset → {out_path.name}")

            if args.save_db:
                # Import here to avoid pulling in DB deps when not needed
                from app.db.session import AsyncSessionLocal
                from app.services.scraper.venue_scraper import save_venues_to_db
                print("  Saving to database...")
                async with AsyncSessionLocal() as db:
                    saved = await save_venues_to_db(venues, db)
                    print(f"  ✅ {saved}/{len(venues)} venues upserted to DB")


if __name__ == "__main__":
    if sys.platform == "win32":
        # Force standard output streams to use UTF-8 on Windows to avoid UnicodeEncodeError
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except AttributeError:
            pass  # Fallback for old environments without reconfigure
    asyncio.run(main())
