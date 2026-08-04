"""
Users API Router
GET  /users/me          — get current user profile
PUT  /users/me          — update profile & settings
GET  /users/me/proposals — list all proposals for current user
GET  /users/me/favorites — list saved favorite venues
POST /users/me/favorites/{venue_id} — add venue to favorites
DELETE /users/me/favorites/{venue_id} — remove venue from favorites
"""
import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
from app.db.session import get_db
from app.models.models import User, Proposal, UserFavorite, Venue
from app.schemas.schemas import (
    UserProfileResponse, UserProfileUpdate, ProposalListItem, VenueResponse
)
from app.core.security import get_current_user

router = APIRouter(prefix="/users", tags=["Users"])

FREE_PLAN_MAX_PROPOSALS = 5


@router.get("/me", response_model=UserProfileResponse)
async def get_profile(current_user: User = Depends(get_current_user)):
    return current_user


@router.put("/me", response_model=UserProfileResponse)
async def update_profile(
    payload: UserProfileUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        if field == "settings":
            # Merge settings dict rather than replace
            merged = dict(current_user.settings or {})
            merged.update(value)
            current_user.settings = merged
        else:
            setattr(current_user, field, value)

    await db.commit()
    await db.refresh(current_user)
    return current_user


@router.get("/me/proposals", response_model=list[ProposalListItem])
async def list_my_proposals(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Proposal)
        .where(or_(
            Proposal.created_by == current_user.id,
            Proposal.co_editor_id == current_user.id,
            Proposal.org_id == current_user.org_id,
        ))
        .order_by(Proposal.created_at.desc())
    )
    proposals = result.scalars().all()
    return [
        ProposalListItem(
            id=p.id,
            status=p.status.value if hasattr(p.status, "value") else p.status,
            input_matrix=p.input_matrix,
            title=(p.content or {}).get("title"),
            budget_total=(p.content or {}).get("budget_breakdown", {}).get("total"),
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p in proposals
    ]


@router.get("/me/proposals/count")
async def count_my_proposals(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Mirrors BOTH caps that POST /proposals/generate actually enforces
    (see proposals.py) — the 5-total-stored cap AND the 3-per-month cap.
    Previously this only reported the stored cap, so the dashboard's
    remaining-slots UI could show room to create (e.g. "3/5") while the
    backend would still 403 on the monthly limit."""
    from datetime import datetime
    from app.models.models import Organization, PlatformRole

    result = await db.execute(
        select(func.count()).where(Proposal.created_by == current_user.id)
    )
    count = result.scalar_one()
    plan = "free"
    try:
        org_res = await db.execute(
            select(Organization).where(Organization.id == current_user.org_id)
        )
        org_obj = org_res.scalar_one_or_none()
        plan = org_obj.plan.value if org_obj else "free"
    except Exception:
        pass

    is_staff = current_user.platform_role != PlatformRole.member
    now = datetime.now()
    first_day_of_month = datetime(now.year, now.month, 1)
    monthly_count_res = await db.execute(
        select(func.count()).where(
            Proposal.created_by == current_user.id,
            Proposal.created_at >= first_day_of_month,
        )
    )
    monthly_count = monthly_count_res.scalar_one()
    monthly_limit = 3 if (plan == "free" and not is_staff) else None

    can_create = plan != "free" or count < FREE_PLAN_MAX_PROPOSALS
    if monthly_limit is not None and monthly_count >= monthly_limit:
        can_create = False

    return {
        "count": count,
        "limit": FREE_PLAN_MAX_PROPOSALS if plan == "free" else None,
        "monthly_count": monthly_count,
        "monthly_limit": monthly_limit,
        "plan": plan,
        "can_create": can_create,
    }


@router.get("/me/favorites", response_model=list[VenueResponse])
async def get_favorites(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Venue)
        .join(UserFavorite, UserFavorite.venue_id == Venue.id)
        .where(UserFavorite.user_id == current_user.id)
        .order_by(UserFavorite.created_at.desc())
    )
    return result.scalars().all()


@router.post("/me/favorites/{venue_id}", status_code=201)
async def add_favorite(
    venue_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Check venue exists
    venue = await db.get(Venue, venue_id)
    if not venue:
        raise HTTPException(status_code=404, detail="Venue not found")

    # Check not already favorited
    existing = await db.execute(
        select(UserFavorite).where(
            UserFavorite.user_id == current_user.id,
            UserFavorite.venue_id == venue_id,
        )
    )
    if existing.scalar_one_or_none():
        return {"message": "Already in favorites"}

    fav = UserFavorite(user_id=current_user.id, venue_id=venue_id)
    db.add(fav)
    await db.commit()
    return {"message": "Added to favorites"}


@router.delete("/me/favorites/{venue_id}", status_code=200)
async def remove_favorite(
    venue_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(UserFavorite).where(
            UserFavorite.user_id == current_user.id,
            UserFavorite.venue_id == venue_id,
        )
    )
    fav = result.scalar_one_or_none()
    if not fav:
        raise HTTPException(status_code=404, detail="Favorite not found")
    await db.delete(fav)
    await db.commit()
    return {"message": "Removed from favorites"}
