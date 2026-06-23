"""
Proposals API Router
POST /proposals/generate — create & generate proposal (async)
GET  /proposals/{id}     — get proposal status + content
POST /proposals/{id}/share — create public voting link
GET  /proposals/public/{token} — public view (no auth)
"""
import uuid
import secrets
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.db.session import get_db, AsyncSessionLocal
from app.models.models import Proposal, User, VoteSession, VoteResponse
from app.schemas.schemas import (
    ProposalCreate, ProposalResponse, ProposalStatusResponse,
    ProposalUpdate,
    VoteSessionCreate, VoteSessionResponse, VoteSubmit
)
from app.core.security import get_current_user
from app.services.ai.orchestrator import generate_proposal
from app.services.venue.search import search_venues, VenueSearchRequest
from app.services.export import export_to_pdf, export_to_xlsx
from fastapi.responses import StreamingResponse

router = APIRouter(prefix="/proposals", tags=["Proposals"])



@router.post("/generate", response_model=ProposalStatusResponse, status_code=202)
async def generate(
    payload: ProposalCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Kick off async proposal generation via Celery. Returns 202 immediately."""
    # Enforce free plan limit: max 5 proposals
    from app.models.models import Organization
    org_res = await db.execute(select(Organization).where(Organization.id == current_user.org_id))
    org = org_res.scalar_one_or_none()
    if org and org.plan.value == "free":
        count_res = await db.execute(
            select(func.count()).where(Proposal.created_by == current_user.id)
        )
        count = count_res.scalar_one()
        if count >= 5:
            raise HTTPException(
                status_code=403,
                detail="FREE_PLAN_LIMIT: Tài khoản Free chỉ được tạo tối đa 5 kế hoạch. Vui lòng nâng cấp lên gói Pro."
            )

    proposal = Proposal(
        org_id=current_user.org_id,
        created_by=current_user.id,
        input_matrix=payload.input_matrix.model_dump(),
        status="pending",
    )
    db.add(proposal)
    await db.commit()
    await db.refresh(proposal)

    # Run AI generation as a background async task in the same event loop.
    # This avoids needing a separate Celery worker process for development.
    import asyncio
    asyncio.create_task(_run_proposal_generation(str(proposal.id)))

    return proposal


async def _run_proposal_generation(proposal_id: str) -> None:
    """Background coroutine: search venues + generate AI proposal content."""
    import uuid as _uuid
    from app.services.venue.search import search_venues, VenueSearchRequest
    from app.services.ai.orchestrator import generate_proposal as _gen
    from app.schemas.schemas import InputMatrix
    import time

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Proposal).where(Proposal.id == _uuid.UUID(proposal_id)))
        proposal = result.scalar_one_or_none()
        if not proposal:
            return
        try:
            proposal.status = "processing"
            await db.commit()

            im = proposal.input_matrix
            start = time.time()

            search_req = VenueSearchRequest(
                query=im.get("soft_requirements") or " ".join(im.get("objectives", [])),
                city=im.get("city", "Ho Chi Minh City"),
                capacity=im.get("team_size"),
                limit=5,
            )
            venues = await search_venues(search_req, db)
            venues_dicts = [v.venue.model_dump() for v in venues]

            input_obj = InputMatrix(**im)
            content = await _gen(input_obj, venues_dicts)

            proposal.content = content
            proposal.status = "done"
            proposal.generation_time_seconds = round(time.time() - start, 2)
            await db.commit()
        except Exception as e:
            proposal.status = "failed"
            proposal.error_message = str(e)
            await db.commit()


@router.get("/public/{token}")
async def get_public_proposal(token: str, db: AsyncSession = Depends(get_db)):
    """Public endpoint — no auth required. Used for employee voting."""
    result = await db.execute(select(VoteSession).where(VoteSession.public_token == token))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Invalid or expired link")
    if session.expires_at and session.expires_at < datetime.now(timezone.utc):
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
    """Submit an employee vote on a venue and RSVP info. No auth required."""
    new_response = VoteResponse(
        session_id=session_id,
        venue_id=payload.venue_id,
        voter_name=payload.voter_name,
        rating=payload.rating,
        voted_date=payload.voted_date,
        feedback=payload.feedback,
        is_attending=payload.is_attending,
        gender=payload.gender,
        dietary_restrictions=payload.dietary_restrictions,
        shirt_size=payload.shirt_size,
        plus_ones=payload.plus_ones,
    )
    db.add(new_response)
    await db.commit()
    return {"message": "Vote and RSVP submitted, thank you!"}


# NOTE: /{proposal_id} MUST come AFTER all static-path routes like /public/{token}
# to avoid FastAPI matching "public" as a UUID proposal_id.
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


@router.put("/{proposal_id}", response_model=ProposalResponse)
async def update_proposal(
    proposal_id: uuid.UUID,
    payload: ProposalUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update a generated proposal's content (Customization feature)."""
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id, Proposal.created_by == current_user.id))
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    
    if proposal.status != "done":
        raise HTTPException(status_code=400, detail="Can only edit completed proposals")

    proposal.content = payload.content
    await db.commit()
    await db.refresh(proposal)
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
        expires_at=datetime.now(timezone.utc) + timedelta(hours=payload.expires_hours),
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

@router.get("/{proposal_id}/votes")
async def get_proposal_votes(
    proposal_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get all votes and RSVP info for a proposal."""
    # Ensure user owns proposal
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id, Proposal.org_id == current_user.org_id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Proposal not found")

    # Fetch all vote sessions
    sessions_res = await db.execute(select(VoteSession).where(VoteSession.proposal_id == proposal_id))
    sessions = sessions_res.scalars().all()
    session_ids = [s.id for s in sessions]

    if not session_ids:
        return {"votes": [], "stats": {}}

    # Fetch responses
    responses_res = await db.execute(select(VoteResponse).where(VoteResponse.session_id.in_(session_ids)))
    responses = responses_res.scalars().all()

    return {
        "total_responses": len(responses),
        "votes": [
            {
                "voter_name": r.voter_name,
                "venue_id": str(r.venue_id) if r.venue_id else None,
                "rating": r.rating,
                "voted_date": r.voted_date,
                "feedback": r.feedback,
                "is_attending": r.is_attending,
                "gender": r.gender,
                "dietary_restrictions": r.dietary_restrictions,
                "shirt_size": r.shirt_size,
                "plus_ones": r.plus_ones,
            } for r in responses
        ]
    }





@router.post("/{proposal_id}/allocate")
async def run_smart_allocation(
    proposal_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Run AI Smart Allocation based on RSVP responses."""
    # Ensure user owns proposal
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id, Proposal.org_id == current_user.org_id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Proposal not found")

    sessions_res = await db.execute(select(VoteSession).where(VoteSession.proposal_id == proposal_id))
    sessions = sessions_res.scalars().all()
    session_ids = [s.id for s in sessions]

    if not session_ids:
        raise HTTPException(status_code=400, detail="No votes to allocate")

    responses_res = await db.execute(
        select(VoteResponse).where(VoteResponse.session_id.in_(session_ids), VoteResponse.is_attending == True)
    )
    attendees = []
    for r in responses_res.scalars().all():
        gender_str = f" (Giới tính: {r.gender})" if r.gender else ""
        attendees.append(f"{r.voter_name}{gender_str}")

    if not attendees:
        raise HTTPException(status_code=400, detail="No attendees confirmed")

    from app.services.ai.orchestrator import generate_smart_allocation
    allocation_result = await generate_smart_allocation(attendees)
    return allocation_result

@router.get("/{proposal_id}/export")
async def export_proposal(
    proposal_id: uuid.UUID,
    format: str = "pdf",
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Export a generated proposal to PDF or DOCX."""
    result = await db.execute(
        select(Proposal).where(Proposal.id == proposal_id, Proposal.org_id == current_user.org_id)
    )
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if not proposal.content or proposal.status != "done":
        raise HTTPException(status_code=400, detail="Proposal content not ready for export")

    # Enforce export limits for free users
    from app.models.models import Organization
    org = await db.get(Organization, current_user.org_id)
    if org and org.plan.value == "free":
        if current_user.export_count >= 5:
            raise HTTPException(
                status_code=403, 
                detail="FREE_PLAN_LIMIT: Bạn đã đạt giới hạn 5 lần xuất file (PDF/Excel) cho tài khoản Free. Vui lòng nâng cấp lên gói Pro."
            )
        
        # Increment export count
        current_user.export_count += 1
        db.add(current_user)
        await db.commit()

    if format.lower() == "pdf":
        file_stream = await export_to_pdf(proposal.content)
        return StreamingResponse(
            file_stream, 
            media_type="application/pdf", 
            headers={"Content-Disposition": f"attachment; filename=proposal_{proposal_id}.pdf"}
        )
    elif format.lower() == "xlsx":
        file_stream = export_to_xlsx(proposal.content)
        return StreamingResponse(
            file_stream, 
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", 
            headers={"Content-Disposition": f"attachment; filename=proposal_{proposal_id}.xlsx"}
        )
    else:
        raise HTTPException(status_code=400, detail="Unsupported format. Use 'pdf' or 'xlsx'")

@router.delete("/{proposal_id}", status_code=200)
async def delete_proposal(
    proposal_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a proposal."""
    result = await db.execute(
        select(Proposal).where(Proposal.id == proposal_id, Proposal.org_id == current_user.org_id)
    )
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    
    await db.delete(proposal)
    await db.commit()
    return {"message": "Proposal deleted successfully"}
