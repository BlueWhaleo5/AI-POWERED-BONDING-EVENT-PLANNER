"""
BondAI FastAPI Application Entry Point
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import get_settings
from app.core.dynamic_settings import init_dynamic_settings
from sqlalchemy import update
from app.db.session import engine, Base, AsyncSessionLocal
from app.db.qdrant import ensure_collection
from app.services.storage import ensure_bucket
from app.models.models import Proposal, ProposalStatus
from app.api.v1.routers import auth, venues, proposals, users, admin, payments, chat
from app.ws.workspace import socket_app

settings = get_settings()


async def _recover_stuck_proposals() -> None:
    """Proposal generation runs as an in-process asyncio task (see
    proposals.py: _run_proposal_generation), not a durable job queue — if the
    server crashes or is redeployed mid-generation, the row is left at
    status="processing" forever with nobody to ever mark it failed. A server
    restart is exactly the moment we can detect that: any proposal still
    "processing" at startup must be orphaned from a run that never finished.
    """
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            update(Proposal)
            .where(Proposal.status == ProposalStatus.processing)
            .values(
                status=ProposalStatus.failed,
                error_message="Server restarted while generating this proposal. Please try generating again.",
            )
        )
        await db.commit()
        if result.rowcount:
            print(f"[WARNING] Recovered {result.rowcount} proposal(s) stuck in 'processing' from a previous run")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: load dynamic settings from JSON file
    init_dynamic_settings()
    # Create tables (dev only) + ensure Qdrant collection
    if settings.APP_ENV == "development":
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    try:
        await ensure_collection()
    except Exception as exc:
        # Qdrant Cloud can be briefly unreachable (network blip, cold start).
        # Venue search will fail until it recovers, but the rest of the API
        # (auth, users, payments, ...) doesn't depend on Qdrant and shouldn't
        # be taken down by it.
        print(f"[WARNING] Qdrant unavailable at startup, continuing without it: {exc}")
    await ensure_bucket()
    await _recover_stuck_proposals()
    print("BondAI backend started")
    yield
    # Shutdown
    await engine.dispose()
    print("BondAI backend stopped")


app = FastAPI(
    title="BondAI API",
    description="AI-powered Teambuilding & Event Planning Platform",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/api/docs" if settings.APP_ENV != "production" else None,
    redoc_url="/api/redoc" if settings.APP_ENV != "production" else None,
)

# CORS — allow Next.js frontend
# allow_credentials=True bắt buộc để HTTP-Only cookies hoạt động cross-origin
_ALLOWED_ORIGINS = (
    ["http://localhost:3000", "http://127.0.0.1:3000"]
    if settings.APP_ENV == "development"
    else ["https://bondai.vercel.app"]
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers
app.include_router(auth.router, prefix="/api/v1")
app.include_router(venues.router, prefix="/api/v1")
app.include_router(proposals.router, prefix="/api/v1")
app.include_router(users.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1")
app.include_router(payments.router, prefix="/api/v1")
app.include_router(chat.router, prefix="/api/v1")

# Mount Socket.IO at /ws — handles WebSocket connections for collaborative editing
# Socket.IO client connects to: ws://localhost:8000/ws/socket.io
app.mount("/ws", socket_app)


@app.middleware("http")
async def exception_logging_middleware(request, call_next):
    import traceback
    try:
        return await call_next(request)
    except Exception as e:
        with open("error.log", "a", encoding="utf-8") as f:
            f.write(f"=== Error on {request.url} ===\n")
            traceback.print_exc(file=f)
            f.write("\n")
        raise e


@app.get("/health")
async def health():
    return {"status": "ok", "env": settings.APP_ENV}
