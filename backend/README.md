# BondAI — Backend (FastAPI)

## Setup

### 1. Create virtual environment
```bash
python -m venv venv
venv\Scripts\activate   # Windows
# source venv/bin/activate  # Mac/Linux
```

### 2. Install dependencies
```bash
pip install -r requirements.txt
playwright install chromium   # For scraping JS-heavy pages
```

### 3. Configure environment
```bash
copy .env.example .env
# Fill in your Supabase, Qdrant Cloud, and Gemini API keys in .env

### 4. Run local services (MinIO & Redis)
```bash
docker-compose up -d
```
MinIO UI: http://localhost:9001 (bondai / bondai_secret)

### 5. Seed initial venue data (FREE — uses OpenStreetMap)
```bash
python scripts/seed_venues.py
```

### 5. Run dev server
```bash
uvicorn app.main:app --reload --port 8000
```

API Docs: http://localhost:8000/api/docs

---

## Free Services Setup

| Service | Free Tier | Sign up |
|---|---|---|
| Supabase (PostgreSQL) | 500MB DB | https://supabase.com |
| Qdrant Cloud (Vector DB) | 1GB cluster | https://cloud.qdrant.io |
| Cloudflare R2 (Storage) | 10GB, 1M class A ops | https://dash.cloudflare.com |
| Google AI Studio (Gemini) | 15 req/min, 1M tokens/day | https://aistudio.google.com |
| Groq (Backup LLM) | Free tier | https://console.groq.com |

## Project Structure
```
backend/
├── app/
│   ├── api/v1/routers/     # Auth, Venues, Proposals endpoints
│   ├── core/               # Config, Security (JWT)
│   ├── db/                 # SQLAlchemy session, Qdrant client
│   ├── models/             # ORM models
│   ├── schemas/            # Pydantic schemas
│   └── services/
│       ├── ai/             # Gemini orchestrator (proposal generation)
│       ├── scraper/        # OSM + Foody scraper (zero cost)
│       └── venue/          # Semantic search service
├── scripts/
│   └── seed_venues.py      # One-time data seeding
├── requirements.txt
└── .env.example
```
