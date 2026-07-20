from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # App
    APP_ENV: str = "development"
    SECRET_KEY: str = "changeme"

    # Database (Supabase PostgreSQL - only use for DB, not storage)
    DATABASE_URL: str
    SUPABASE_URL: str = ""
    SUPABASE_ANON_KEY: str = ""
    SUPABASE_SERVICE_KEY: str = ""

    # Qdrant
    QDRANT_URL: str
    QDRANT_API_KEY: str
    QDRANT_COLLECTION_NAME: str = "bondai_venues"
    # Custom sharding: one shard key per province/city (~63 in Vietnam + headroom).
    # Search/upsert always scope by city, so Qdrant routes straight to that
    # province's shard instead of scanning the whole collection.
    QDRANT_SHARD_NUMBER: int = 64

    # LLM (Free)
    GOOGLE_API_KEY: str
    GEMINI_MODEL: str = "gemini-2.0-flash"
    GEMINI_API_KEY: str = ""
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    USE_MOCK_LLM: bool = False

    # Cohere Rerank v3 — free tier 1000 req/month
    # https://dashboard.cohere.com → API Keys
    # Leave blank to skip reranking (falls back to Qdrant ANN scores)
    COHERE_API_KEY: str = ""

    # Stripe Payment (https://dashboard.stripe.com)
    STRIPE_SECRET_KEY: str = ""          # sk_test_... or sk_live_...
    STRIPE_PUBLISHABLE_KEY: str = ""     # pk_test_... or pk_live_...
    STRIPE_WEBHOOK_SECRET: str = ""      # whsec_... (from stripe listen CLI or Dashboard)
    STRIPE_PRICE_PRO_ID: str = ""        # price_xxx — create in Stripe Dashboard → Products

    # MoMo Payment (https://developers.momo.vn) — domestic VND alternative to
    # Stripe. MoMo has no self-serve recurring-billing API (that needs a
    # separate merchant agreement), so this is a ONE-TIME monthly charge:
    # each month the user gets a reminder + a fresh MoMo payment link that
    # extends current_period_end by 30 days on success.
    # Defaults below are the sandbox test credentials commonly published in
    # MoMo's developer docs (developers.momo.vn) as of this writing — MoMo
    # can rotate these, so verify against their docs if requests start
    # failing signature checks. Swap for real merchant credentials (from
    # MoMo Business Portal) before going to production.
    MOMO_PARTNER_CODE: str = "MOMO"
    MOMO_ACCESS_KEY: str = "F8BBA842ECF85"
    MOMO_SECRET_KEY: str = "K951B6PE1waDMi640xX08PD3vg6EkVlz"
    # Must be a URL MoMo's servers can reach from the internet (not
    # localhost) — use ngrok/cloudflared in dev, your real domain in prod.
    BACKEND_PUBLIC_URL: str = "http://localhost:8000"

    # Google Places API — optional enrichment for OSM-sourced venues
    # (rating, review_count, price tier, formatted address, photos).
    # OSM has near-zero coverage of these fields; Places fills the gap.
    # Leave blank to skip enrichment (scraper still works, just thinner data).
    GOOGLE_PLACES_API_KEY: str = ""
    # Hard cap on Places API calls (Find Place + Details, ~2 calls/venue) per
    # single scrape run — Places is a *paid* API (Google grants ~$200/month
    # free credit, then bills per request, more for rating/price/photo
    # fields). This cap is the safety valve that keeps a big seed run (or an
    # accidental re-run) from silently burning through quota/credit. Lower it
    # for cautious testing, raise it once you're confident about the cost
    # per run; 0 disables enrichment outright regardless of the API key.
    GOOGLE_PLACES_MAX_ENRICH_PER_RUN: int = 50

    # Goong Maps API — optional enrichment for OSM venues (Vietnamese-first)
    # Free tier: 10,000 requests/month, no credit card required.
    # Fills: formatted_address (VN), avg_rating, review_count for matched places.
    # Register at: https://account.goong.io/
    # Leave blank to skip Goong enrichment (scraper still works without it).
    GOONG_API_KEY: str = ""

    # Mapillary API — free street-level images by GPS coordinates (Meta/Mapillary)
    # Free developer access — no credit card required.
    # Register at: https://www.mapillary.com/dashboard/developers
    #   → Register Application → copy the "Client Token" (starts with MLY|...)
    # Leave blank to skip Mapillary enrichment.
    MAPILLARY_ACCESS_TOKEN: str = ""

    ENABLE_AI_ENRICHMENT: bool = True

    # ─── OTA Integration (LiteAPI / TravelPayouts) ─────────────────────────────
    # LiteAPI (Nuitée Connect) — hotel search + real-time pricing
    # Free for core booking flow. Register: https://dashboard.liteapi.travel
    # Sandbox key starts with "sand_", production key starts with "sand_" → swap
    # when going live.
    LITEAPI_KEY: str = ""
    # TravelPayouts affiliate marker (for commission tracking on booking links)
    TRAVELPAYOUTS_MARKER: str = ""

    EMBEDDING_MODEL: str = "models/gemini-embedding-001"

    # ─── SMTP Email ─────────────────────────────────────────────────────────────
    # Gmail: dùng App Password (không phải password Gmail thông thường)
    # Bật 2FA → https://myaccount.google.com/apppasswords → tạo App Password
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 465
    SMTP_SECURE: bool = True          # True = SSL (port 465), False = STARTTLS (587)
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_NAME: str = "BondAI"
    SMTP_FROM_EMAIL: str = ""
    # Public base URL dùng trong nội dung email (link kế hoạch)
    FRONTEND_URL: str = "http://localhost:3000"

    # Redis (local Docker or Upstash in prod)
    REDIS_URL: str = "redis://localhost:6379/0"

    # S3-Compatible Object Storage
    # Dev:  MinIO (docker-compose)
    # Prod: Cloudflare R2 (free 10GB) — same code, just change .env
    S3_ENDPOINT_URL: str = "http://localhost:9000"
    S3_ACCESS_KEY: str = "bondai"
    S3_SECRET_KEY: str = "bondai_secret"
    S3_REGION: str = "us-east-1"          # MinIO ignores this; R2 uses "auto"
    S3_BUCKET_VENUES: str = "bondai-venues"
    S3_BUCKET_SPATIAL: str = "bondai-spatial"
    S3_BUCKET_RAW: str = "bondai-raw"
    # Public base URL for serving files
    # Dev:  http://localhost:9000
    # Prod: https://pub-xxxx.r2.dev  (Cloudflare R2 public domain)
    S3_PUBLIC_URL: str = "http://localhost:9000"

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    return Settings()
