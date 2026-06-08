"""
Proposals API Router
POST /proposals/generate — create & generate proposal (async)
GET  /proposals/{id}     — get proposal status + content
POST /proposals/{id}/share — create public voting link
GET  /proposals/public/{token} — public view (no auth)
"""
import uuid
import secrets
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.db.session import get_db
from app.models.models import Proposal, User, VoteSession, VoteResponse
from app.schemas.schemas import (
    ProposalCreate, ProposalResponse, ProposalStatusResponse,
    VoteSessionCreate, VoteSessionResponse, VoteSubmit
)
from app.core.security import get_current_user
from app.services.ai.orchestrator import generate_proposal
from app.services.venue.search import search_venues, VenueSearchRequest

router = APIRouter(prefix="/proposals", tags=["Proposals"])


async def _run_proposal_generation(proposal_id: uuid.UUID, db: AsyncSession):
    """Background task: search venues → generate proposal → save result."""
    import time
    start = time.time()

    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id))
    proposal = result.scalar_one_or_none()
    if not proposal:
        return

    try:
        proposal.status = "processing"
        await db.commit()

        im = proposal.input_matrix
        # Step 1: find relevant venues semantically
        search_req = VenueSearchRequest(
            query=im.get("soft_requirements") or " ".join(im.get("objectives", [])),
            city=im.get("city"),
            capacity=im.get("team_size"),
            limit=5,
        )
        venues = await search_venues(search_req, db)
        venues_dicts = [v.venue.model_dump() for v in venues]

        # Step 2: AI generate proposal
        from app.schemas.schemas import InputMatrix
        input_obj = InputMatrix(**im)
        content = await generate_proposal(input_obj, venues_dicts)

        proposal.content = content
        proposal.status = "done"
        proposal.generation_time_seconds = round(time.time() - start, 2)

    except Exception as e:
        proposal.status = "failed"
        proposal.error_message = str(e)

    await db.commit()


@router.post("/generate", response_model=ProposalStatusResponse, status_code=202)
async def generate(
    payload: ProposalCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Kick off async proposal generation. Returns immediately with task ID."""
    proposal = Proposal(
        org_id=current_user.org_id,
        created_by=current_user.id,
        input_matrix=payload.input_matrix.model_dump(),
        status="pending",
    )
    db.add(proposal)
    await db.commit()
    await db.refresh(proposal)

    background_tasks.add_task(_run_proposal_generation, proposal.id, db)
    return proposal


@router.get("/{proposal_id}", response_model=ProposalResponse)
async def get_proposal(
    proposal_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Proposal).where(Proposal.id == proposal_id, Proposal.org_id == current_user.org_id)
    )
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    return proposal


@router.post("/{proposal_id}/share", response_model=VoteSessionResponse)
async def create_vote_session(
    proposal_id: uuid.UUID,
    payload: VoteSessionCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a public voting link for employees."""
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id))
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")

    token = secrets.token_urlsafe(32)
    session = VoteSession(
        proposal_id=proposal_id,
        public_token=token,
        expires_at=datetime.utcnow() + timedelta(hours=payload.expires_hours),
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)

    return VoteSessionResponse(
        id=session.id,
        public_token=token,
        voting_url=f"/vote/{token}",  # Frontend will prefix with domain
        expires_at=session.expires_at,
    )


@router.get("/public/{token}")
async def get_public_proposal(token: str, db: AsyncSession = Depends(get_db)):
    """Public endpoint — no auth required. Used for employee voting."""
    result = await db.execute(select(VoteSession).where(VoteSession.public_token == token))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Invalid or expired link")
    if session.expires_at and session.expires_at < datetime.utcnow():
        raise HTTPException(status_code=410, detail="Voting link has expired")

    proposal_result = await db.execute(select(Proposal).where(Proposal.id == session.proposal_id))
    proposal = proposal_result.scalar_one()

    return {"session_id": str(session.id), "proposal": proposal.content}


@router.post("/vote/{session_id}", status_code=201)
async def submit_vote(
    session_id: uuid.UUID,
    payload: VoteSubmit,
    db: AsyncSession = Depends(get_db),
):
    """Submit an employee vote on a venue. No auth required."""
    response = VoteResponse(
        session_id=session_id,
        venue_id=payload.venue_id,
        voter_name=payload.voter_name,
        rating=payload.rating,
        feedback=payload.feedback,
    )
    db.add(response)
    await db.commit()
    return {"message": "Vote submitted, thank you!"}
