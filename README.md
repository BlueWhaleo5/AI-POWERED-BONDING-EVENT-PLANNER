# BondAI

> AI-powered Teambuilding & Event Planning Platform — Built with **zero cloud costs** in mind.

## Stack

| Layer | Tech | Cost |
|---|---|---|
| Frontend | Next.js 15 + TailwindCSS | **Free** (Vercel) |
| Backend | FastAPI + Python 3.12 | **Free** (run local) |
| Database | Supabase PostgreSQL | **Free** (500MB) |
| Vector DB | Qdrant Cloud | **Free** (1GB) |
| LLM | Gemini 1.5 Flash / Groq | **Free** (rate limit) |
| Data Source | OpenStreetMap Overpass API | **Free** |
| Storage | Supabase Storage | **Free** (5GB) |

## Quick Start

```bash
# 1. Backend
cd backend
python -m venv venv && venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env  # Fill in API keys
python scripts/seed_venues.py  # Seed initial venue data
uvicorn app.main:app --reload

# 2. Frontend
cd frontend
npm install
npm run dev
```

## Project Structure

```
BONDAI/
├── README.md          
├── backend/
│ ├── .env.example      ← Config template (fill in API keys)
│ ├── requirements.txt  ← All Python deps
│ ├── README.md         ← Backend setup guide
│ └── app/
│     ├── main.py       ← FastAPI entry point
│     ├── core/
│     │   ├── config.py      ← Pydantic Settings (env vars)
│     │   └── security.py    ← JWT auth + password hashing
│     ├── db/
│     │   ├── session.py        ← SQLAlchemy async engine (Supabase)
│     │   └── qdrant.py         ← Qdrant Cloud client
│     ├── models/models.py      ← All ORM models (7 tables)
│     ├── schemas/schemas.py    ← Pydantic v2 request/response schemas
│     ├── api/v1/routers/
│     │   ├── auth.py           ← /register /login /me
│     │   ├── venues.py         ← /search /seed/osm /{id}
│     │   └── proposals.py      ← /generate /{id} /share /vote
│  └── services/
│  ├── ai/orchestrator.py       ← Gemini Flash → Groq fallback
│  ├── venue/search.py          ← Semantic search (Gemini embed + Qdrant)
│  └── scraper/scraper.py       ← OSM + Foody scraper (0đ)
└── frontend/                   ← Next.js 15 (scaffolded)
```

## API Documentation

Start the backend and visit: http://localhost:8000/api/docs
