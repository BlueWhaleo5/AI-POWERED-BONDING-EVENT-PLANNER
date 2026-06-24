"""
[DEPRECATED] OSM enrichment pipeline — no longer in use.

This script used to enrich venue data via OSM Nominatim, Wikimedia Commons,
Mapillary and Goong Maps. It has been replaced by:

    scripts/import_google_scraper.py

which reads directly from Google Maps CSV / Coreclaw JSON datasets stored in
MinIO (bondai-raw/raw/google-scraper/**) and imports them into PostgreSQL + Qdrant.

Kept here for historical reference only — do NOT run.
"""
raise SystemExit(
    "enrich_existing.py is deprecated. Use: python scripts/import_google_scraper.py"
)
