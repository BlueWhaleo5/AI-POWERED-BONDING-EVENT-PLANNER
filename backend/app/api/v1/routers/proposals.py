"""
Proposals API Router
POST /proposals/generate â€” create & generate proposal (async)
GET  /proposals/{id}     â€” get proposal status + content
POST /proposals/{id}/share â€” create public voting link
GET  /proposals/public/{token} â€” public view (no auth)
"""
import uuid
import secrets
import logging
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
from sqlalchemy.exc import IntegrityError
from app.db.session import get_db, AsyncSessionLocal
from app.services.storage import upload_image
from app.models.models import (
    Proposal, User, VoteSession, VoteResponse,
    VenueSuggestion, VenueSuggestionVote, Workspace, Comment,
    VoteSessionNotification, Organization,
)
from app.schemas.schemas import (
    ProposalCreate, ProposalResponse, ProposalStatusResponse,
    ProposalUpdate, ChecklistProgressUpdate,
    VoteSessionCreate, VoteSessionResponse, VoteSubmit,
    CoEditorSet, VenueSuggestionCreate, VenueSuggestionVoteToggle, VenueSuggestionItem,
    CommentCreate, PublicCommentCreate, CommentResponse,
    VoteSessionNotificationResponse,
)
from app.core.security import get_current_user
from app.services.ai.orchestrator import generate_proposal, summarize_votes
from app.ws.workspace import sio
from app.services.venue.search import search_venues, VenueSearchRequest
from app.services.export import export_to_pdf, export_to_xlsx
from fastapi.responses import StreamingResponse

router = APIRouter(prefix="/proposals", tags=["Proposals"])
logger = logging.getLogger(__name__)

# Keep strong references to in-flight background generation tasks — asyncio
# only holds a weak reference to a bare create_task() result, so without this
# the task can be garbage-collected mid-run and silently abort generation.
_background_tasks: set = set()


def _spawn_background_task(coro) -> None:
    import asyncio
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


def _require_editor(proposal: Proposal, current_user: User) -> None:
    """Only the creator or the designated co-editor may mutate a plan."""
    if current_user.id not in (proposal.created_by, proposal.co_editor_id) and current_user.email != proposal.co_editor_email:
        raise HTTPException(status_code=403, detail="Chỉ người tạo hoặc đồng biên tập mới được chỉnh sửa kế hoạch này")


async def _get_session_or_404(token: str, db: AsyncSession) -> VoteSession:
    result = await db.execute(select(VoteSession).where(VoteSession.public_token == token))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Invalid or expired link")
    if session.expires_at and session.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="Voting link has expired")
    return session


async def _get_or_create_workspace(proposal_id: uuid.UUID, db: AsyncSession) -> Workspace:
    result = await db.execute(select(Workspace).where(Workspace.proposal_id == proposal_id))
    workspace = result.scalar_one_or_none()
    if workspace:
        return workspace
    workspace = Workspace(proposal_id=proposal_id)
    db.add(workspace)
    try:
        await db.commit()
    except IntegrityError:
        # The draft page fires several comment-loading requests in parallel
        # on mount (one per tab/item_ref) — two can both see "no workspace
        # yet" and race to insert, and the loser hits
        # workspaces_proposal_id_key (observed live: 500 on GET
        # /proposals/{id}/comments). The winner's row is what we want here.
        await db.rollback()
        result = await db.execute(select(Workspace).where(Workspace.proposal_id == proposal_id))
        return result.scalar_one()
    await db.refresh(workspace)
    return workspace



@router.post("/generate", response_model=ProposalStatusResponse, status_code=202)
async def generate(
    payload: ProposalCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Kick off async proposal generation via Celery. Returns 202 immediately."""
    # Enforce free plan limit: 5 stored in total, 3 new proposals per month.
    # Platform staff (moderator/smod/admin) are exempt from the monthly cap —
    # they still can't exceed the 5-stored cap, same as any other free user.
    from app.models.models import Organization, PlatformRole
    from datetime import datetime
    org_res = await db.execute(select(Organization).where(Organization.id == current_user.org_id))
    org = org_res.scalar_one_or_none()
    is_staff = current_user.platform_role != PlatformRole.member
    if org and org.plan.value == "free":
        # Check total stored (applies to everyone on the free plan, staff included)
        count_res = await db.execute(select(func.count()).where(Proposal.created_by == current_user.id))
        total_count = count_res.scalar_one()
        if total_count >= 5:
            raise HTTPException(
                status_code=403,
                detail="FREE_PLAN_LIMIT: Tài khoản Free chỉ được lưu trữ tối đa 5 kế hoạch. Vui lòng xóa kế hoạch cũ hoặc nâng cấp gói Pro.",
            )

        # Check monthly generations (staff bypass this cap)
        if not is_staff:
            now = datetime.now()
            first_day_of_month = datetime(now.year, now.month, 1)
            monthly_count_res = await db.execute(
                select(func.count()).where(
                    Proposal.created_by == current_user.id,
                    Proposal.created_at >= first_day_of_month
                )
            )
            monthly_count = monthly_count_res.scalar_one()
            if monthly_count >= 3:
                raise HTTPException(
                    status_code=403,
                    detail="FREE_PLAN_LIMIT: Tài khoản Free chỉ được tạo tối đa 3 kế hoạch mới mỗi tháng. Vui lòng nâng cấp lên gói Pro để tạo không giới hạn.",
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
    _spawn_background_task(_run_proposal_generation(str(proposal.id)))

    return proposal


async def _check_venue_availability(venue_id: uuid.UUID, event_date: str) -> bool:
    """Mock API to check venue availability cho một ngày cụ thể."""
    import hashlib
    # Giả lập logic kiểm tra API: sử dụng hash để tạo kết quả nhất quán
    hasher = hashlib.md5(f"{venue_id}-{event_date}".encode())
    # 80% khả năng còn phòng
    return int(hasher.hexdigest(), 16) % 100 < 80


async def _run_proposal_generation(proposal_id: str) -> None:
    """Background coroutine: search venues + generate AI proposal content."""
    import uuid as _uuid
    from app.services.venue.search import search_venues, search_venues_by_type_pattern, VenueSearchRequest
    from app.services.ai.orchestrator import generate_proposal as _gen
    from app.schemas.schemas import InputMatrix
    import time

    async with AsyncSessionLocal() as db:
        proposal = None
        try:
            result = await db.execute(select(Proposal).where(Proposal.id == _uuid.UUID(proposal_id)))
            proposal = result.scalar_one_or_none()
            if not proposal:
                return

            proposal.status = "processing"
            await db.commit()

            im = proposal.input_matrix
            start = time.time()

            team_size = im.get("team_size") or 1
            budget_total = im.get("budget_total") or 0
            # Cap venue suggestions at the full per-person budget — a venue
            # priced above that alone would blow the entire budget before
            # transport/catering/activities get a cent. Venues with unknown
            # price aren't excluded (see search.py fallback), only ones
            # confirmed too expensive are filtered out here.
            budget_per_person = (budget_total / team_size) if (budget_total and team_size) else None

            # Cohere Rerank is a Pro-plan perk — free orgs get plain ANN order.
            org_res = await db.execute(select(Organization).where(Organization.id == proposal.org_id))
            org = org_res.scalar_one_or_none()
            use_rerank = not (org and org.plan.value == "free")

            # Fetch venue candidates PER CATEGORY (hotel / restaurant / activity)
            # instead of one blended top-N semantic search. A single ranked
            # query sometimes surfaces only 1-2 categories in its top slots
            # (e.g. mostly attractions, zero restaurants) — that starved the
            # rule-based schedule builder of real restaurant names for entire
            # trips, forcing every meal slot into the "no data" placeholder
            # even though the DB actually has restaurants for the city; they
            # just never ranked highly enough in the single blended query.
            #
            # The category fetch itself uses search_venues_by_type_pattern
            # (substring match on venue_types), NOT the Qdrant-backed
            # search_venues (exact match via MatchAny) — the real DB taxonomy
            # has hundreds of cuisine/type-specific subtypes that suffix a
            # base category (seafood_restaurant, resort_hotel, buddhist_temple,
            # historical_landmark, ...) which an exact "restaurant"/"hotel"/
            # "landmark" filter would silently miss almost entirely. Keyword
            # lists here are kept in sync with the classification buckets in
            # `_build_rule_based_proposal` (orchestrator.py).
            base_query = im.get("soft_requirements") or " ".join(im.get("objectives", []))
            city_val = im.get("city", "Ho Chi Minh City")

            hotel_results, restaurant_results, activity_results = [
                await search_venues_by_type_pattern(
                    city=city_val, type_keywords=keywords, limit=limit, db=db,
                    capacity=cap, max_price_per_person=budget_per_person,
                )
                for keywords, limit, cap in [
                    (["hotel", "resort", "homestay"], 6, team_size),
                    (["restaurant", "food_court", "eatery", "bistro", "buffet", "dining",
                      "quan_an", "an_uong", "nha_hang"], 10, None),
                    (["attraction", "entertainment", "amusement", "park", "beach", "tourist",
                      "landmark", "museum", "zoo", "waterpark", "water_park", "cinema",
                      "karaoke", "spa", "tour", "teambuilding", "outdoor", "adventure",
                      "sightseeing", "recreation", "club", "temple", "pagoda", "church"], 8, None),
                ]
            ]
            # Broad semantic safety net (query-relevance ranked, Qdrant-backed)
            # in case category tags don't match the DB taxonomy at all for
            # this city, or the query itself should influence which venues
            # surface (e.g. soft_requirements mentioning a specific vibe).
            general_results = await search_venues(
                VenueSearchRequest(
                    query=base_query, city=city_val, capacity=team_size,
                    max_price_per_person=budget_per_person, use_rerank=use_rerank, limit=15,
                ),
                db,
            )

            raw_venues = []
            seen_ids = set()
            for group in (hotel_results, restaurant_results, activity_results, general_results):
                for r in group:
                    if r.venue.id not in seen_ids:
                        seen_ids.add(r.venue.id)
                        raw_venues.append(r)

            # Kiểm tra tình trạng phòng (Availability Check)
            event_date = im.get("event_date")
            duration_days = im.get("duration_days") or 1
            checkin, checkout = None, None
            if event_date:
                try:
                    checkin = event_date
                    dt = datetime.strptime(event_date, "%Y-%m-%d")
                    checkout = (dt + timedelta(days=duration_days)).strftime("%Y-%m-%d")
                except ValueError:
                    pass

            from app.services.ota import match_venue_to_hotel, get_hotel_rates
            import logging
            logger = logging.getLogger(__name__)

            # Check favorite hotel name from requirements
            fav_hotel_name = None
            reqs = im.get("soft_requirements") or ""
            if "Ưu tiên địa điểm:" in reqs:
                fav_hotel_name = reqs.split("Ưu tiên địa điểm:")[-1].strip()

            fav_hotel_unavailable = False
            venues = []

            for v in raw_venues:
                venue_obj = v.venue
                is_hotel = any(kw in vt.lower() for vt in (venue_obj.venue_types or []) for kw in ["hotel", "resort", "homestay"])
                
                # Check local mock availability first
                if event_date:
                    local_avail = await _check_venue_availability(venue_obj.id, event_date)
                    if not local_avail:
                        if fav_hotel_name and fav_hotel_name.lower() in venue_obj.name.lower():
                            fav_hotel_unavailable = True
                        continue

                # For hotels, check real-time LiteAPI availability
                if is_hotel and checkin and checkout:
                    try:
                        liteapi_id = venue_obj.liteapi_hotel_id
                        if not liteapi_id:
                            match = await match_venue_to_hotel(venue_obj.name, venue_obj.latitude, venue_obj.longitude)
                            if match:
                                # venue_obj is a VenueResponse (Pydantic, from
                                # the search result) not the ORM Venue row, so
                                # it can't be mutated/committed here to cache
                                # the match — enrich_proposal_ota does that
                                # caching correctly later in this same
                                # generation flow via the actual DB row. Just
                                # use the match for this filtering decision.
                                liteapi_id = match.hotel_id
                        
                        if liteapi_id:
                            rates = await get_hotel_rates([liteapi_id], checkin, checkout, adults=2)
                            if not rates or not rates[0].available:
                                # Fully booked! Filter it out.
                                if fav_hotel_name and fav_hotel_name.lower() in venue_obj.name.lower():
                                    fav_hotel_unavailable = True
                                continue
                    except Exception as e:
                        logger.warning(f"Error checking real-time availability for {venue_obj.name}: {e}")

                venues.append(v)
                # No hard cap here anymore: raw_venues is already bounded by
                # the per-category search limits above (hotel/restaurant/
                # activity/general), and the rule-based schedule builder
                # benefits from having the full category spread available —
                # capping at 5 total used to be what threw away restaurant
                # coverage in favor of whatever ranked highest overall.

            # Fallback nếu tất cả đều hết phòng
            if not venues and raw_venues:
                venues = raw_venues[:15]

            venues_dicts = [v.venue.model_dump() for v in venues]

            input_obj = InputMatrix(**im)
            content = await _gen(input_obj, venues_dicts)

            # Prepend warning to executive_summary if favorite hotel is unavailable
            if fav_hotel_unavailable and fav_hotel_name:
                orig_summary = content.get("executive_summary") or ""
                warning = f"(Lưu ý: Khách sạn '{fav_hotel_name}' bạn yêu thích hiện đã hết phòng trong thời gian này. Hệ thống đã tự động chọn đề xuất một khách sạn khác phù hợp hơn). "
                content["executive_summary"] = warning + orig_summary

            from app.services.ota import enrich_proposal_ota
            content = await enrich_proposal_ota(content, im, db)

            proposal.content = content
            proposal.status = "done"
            proposal.generation_time_seconds = round(time.time() - start, 2)
            await db.commit()
        except Exception as e:
            import traceback
            err_detail = f"{type(e).__name__}: {str(e)}"
            if proposal is not None:
                proposal.status = "failed"
                proposal.error_message = err_detail
                await db.commit()
            # Log full traceback to error.log for debugging
            with open("error.log", "a", encoding="utf-8") as f:
                f.write(f"=== Proposal Generation Failed (id={proposal_id}) ===\n")
                traceback.print_exc(file=f)
                f.write(f"Error: {err_detail}\n\n")


@router.get("/public/{token}")
async def get_public_proposal(token: str, db: AsyncSession = Depends(get_db)):
    """Public endpoint — no auth required. Used for employee voting."""
    session = await _get_session_or_404(token, db)

    proposal_result = await db.execute(select(Proposal).where(Proposal.id == session.proposal_id))
    proposal = proposal_result.scalar_one()

    if proposal.status != "done":
        raise HTTPException(status_code=409, detail=f"Proposal is not ready yet (status: {proposal.status})")

    # `content` (the JSONB the creator edits) never carries `input_matrix` —
    # it's a separate column. Merge it in here (response-only, not persisted)
    # so the vote page can derive things like the survey date options from
    # the plan's actual event_date/duration_days.
    public_proposal = {**(proposal.content or {}), "input_matrix": proposal.input_matrix}
    return {"session_id": str(session.id), "proposal": public_proposal}


@router.post("/vote/{session_id}", status_code=201)
async def submit_vote(
    session_id: uuid.UUID,
    payload: VoteSubmit,
    db: AsyncSession = Depends(get_db),
):
    """Submit an employee vote on a venue and RSVP info. No auth required.

    Upserts on (session_id, voter_name) — a resubmit (double-click, retry
    after a timeout, or the voter deliberately changing their answer) updates
    the same row instead of creating a duplicate, which would otherwise
    double-count that person in run_smart_allocation's headcount/grouping.
    """
    session_result = await db.execute(select(VoteSession).where(VoteSession.id == session_id))
    session = session_result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Invalid voting session")
    if session.expires_at and session.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="Voting link has expired")

    existing_result = await db.execute(
        select(VoteResponse).where(
            VoteResponse.session_id == session_id,
            VoteResponse.voter_name == payload.voter_name,
        )
    )
    response = existing_result.scalar_one_or_none()

    fields = dict(
        venue_id=payload.venue_id,
        rating=payload.rating,
        voted_date=payload.voted_date,
        feedback=payload.feedback,
        is_attending=payload.is_attending,
        gender=payload.gender,
        dietary_restrictions=payload.dietary_restrictions,
        shirt_size=payload.shirt_size,
        plus_ones=payload.plus_ones,
    )

    if response:
        for key, value in fields.items():
            setattr(response, key, value)
    else:
        db.add(VoteResponse(session_id=session_id, voter_name=payload.voter_name, **fields))

    try:
        await db.commit()
    except IntegrityError:
        # Concurrent double-submit raced past the check above — the other
        # request already saved this voter's response, so this one is a
        # no-op rather than a duplicate.
        await db.rollback()

    return {"message": "Vote and RSVP submitted, thank you!"}


@router.post("/public/{token}/suggest-venue", response_model=VenueSuggestionItem, status_code=201)
async def suggest_venue(
    token: str,
    payload: VenueSuggestionCreate,
    db: AsyncSession = Depends(get_db),
):
    """Propose a venue for the group to vote on. No auth required."""
    session = await _get_session_or_404(token, db)

    suggestion = VenueSuggestion(
        session_id=session.id,
        venue_id=payload.venue_id,
        venue_name=payload.venue_name,
        note=payload.note,
        suggested_by_name=payload.suggested_by_name,
    )
    db.add(suggestion)
    await db.commit()
    await db.refresh(suggestion)

    # Notification & Realtime Emit
    notification = VoteSessionNotification(
        session_id=session.id,
        notification_type="new_suggestion",
        message=f"{payload.suggested_by_name} vừa đề xuất địa điểm: {payload.venue_name}",
        meta_data={"author_name": payload.suggested_by_name, "venue_name": payload.venue_name}
    )
    db.add(notification)
    await db.commit()
    await db.refresh(notification)
    
    await sio.emit("new_suggestion", {
        "id": str(suggestion.id),
        "venue_name": suggestion.venue_name,
        "suggested_by_name": suggestion.suggested_by_name,
        "notification": {
            "message": notification.message,
            "created_at": notification.created_at.isoformat(),
            "meta_data": notification.meta_data,
        }
    }, room=token)

    return VenueSuggestionItem(
        id=suggestion.id, venue_id=suggestion.venue_id, venue_name=suggestion.venue_name,
        note=suggestion.note, suggested_by_name=suggestion.suggested_by_name,
        vote_count=0, voter_names=[], created_at=suggestion.created_at,
    )


@router.get("/public/{token}/suggestions", response_model=list[VenueSuggestionItem])
async def list_public_suggestions(token: str, db: AsyncSession = Depends(get_db)):
    """List member-proposed venues for this plan, with vote counts. No auth required."""
    session = await _get_session_or_404(token, db)

    result = await db.execute(
        select(VenueSuggestion).where(VenueSuggestion.session_id == session.id)
    )
    suggestions = result.scalars().all()

    items = []
    for s in suggestions:
        votes_res = await db.execute(select(VenueSuggestionVote.voter_name).where(VenueSuggestionVote.suggestion_id == s.id))
        voter_names = [v[0] for v in votes_res.all()]
        items.append(VenueSuggestionItem(
            id=s.id, venue_id=s.venue_id, venue_name=s.venue_name, note=s.note,
            suggested_by_name=s.suggested_by_name, vote_count=len(voter_names),
            voter_names=voter_names, created_at=s.created_at,
        ))
    items.sort(key=lambda i: i.vote_count, reverse=True)
    return items


@router.post("/public/{token}/suggestions/{suggestion_id}/vote")
async def toggle_public_suggestion_vote(
    token: str,
    suggestion_id: uuid.UUID,
    payload: VenueSuggestionVoteToggle,
    db: AsyncSession = Depends(get_db),
):
    """Vote or unvote (toggle) a proposed venue, identified by name. No auth required."""
    session = await _get_session_or_404(token, db)

    suggestion_res = await db.execute(
        select(VenueSuggestion).where(VenueSuggestion.id == suggestion_id, VenueSuggestion.session_id == session.id)
    )
    suggestion_obj = suggestion_res.scalar_one_or_none()
    if not suggestion_obj:
        raise HTTPException(status_code=404, detail="Suggestion not found")

    existing_res = await db.execute(
        select(VenueSuggestionVote).where(
            VenueSuggestionVote.suggestion_id == suggestion_id,
            VenueSuggestionVote.voter_name == payload.voter_name,
        )
    )
    existing_vote = existing_res.scalar_one_or_none()
    if existing_vote:
        await db.delete(existing_vote)
        await db.commit()
        
        await sio.emit("suggestion_voted", {
            "suggestion_id": str(suggestion_id),
            "voter_name": payload.voter_name,
            "voted": False
        }, room=token)
        
        return {"voted": False}

    db.add(VenueSuggestionVote(suggestion_id=suggestion_id, voter_name=payload.voter_name))

    # Notification & Realtime Emit
    notification = VoteSessionNotification(
        session_id=session.id,
        notification_type="new_vote",
        message=f"{payload.voter_name} vừa bình chọn cho {suggestion_obj.venue_name}",
        meta_data={"author_name": payload.voter_name}
    )
    db.add(notification)
    try:
        await db.commit()
    except IntegrityError:
        # A double-click or slow-network retry raced past the existing_vote
        # check above and lost to another in-flight request for the same
        # (suggestion_id, voter_name) — that request already recorded the
        # vote, so this one is a no-op success rather than a 500.
        await db.rollback()
        return {"voted": True}
    await db.refresh(notification)

    await sio.emit("suggestion_voted", {
        "suggestion_id": str(suggestion_id),
        "voter_name": payload.voter_name,
        "voted": True,
        "notification": {
            "message": notification.message,
            "created_at": notification.created_at.isoformat(),
            "meta_data": notification.meta_data,
        }
    }, room=token)
    
    return {"voted": True}


@router.get("/public/{token}/comments", response_model=list[CommentResponse])
async def list_public_comments(token: str, item_ref: str | None = None, db: AsyncSession = Depends(get_db)):
    """List comments for this plan, optionally filtered by item_ref. No auth required."""
    session = await _get_session_or_404(token, db)
    workspace = await _get_or_create_workspace(session.proposal_id, db)

    query = select(Comment).where(Comment.workspace_id == workspace.id)
    if item_ref:
        query = query.where(Comment.item_ref == item_ref)
    result = await db.execute(query.order_by(Comment.created_at.desc()))
    comments = result.scalars().all()

    return [
        CommentResponse(
            id=c.id, item_ref=c.item_ref, content=c.content,
            author_name=c.guest_name or "Ẩn danh", created_at=c.created_at,
        ) for c in comments
    ]


@router.post("/public/{token}/comments", response_model=CommentResponse, status_code=201)
async def add_public_comment(token: str, payload: PublicCommentCreate, db: AsyncSession = Depends(get_db)):
    """Post a comment on a plan item via the share link. No auth required."""
    session = await _get_session_or_404(token, db)
    workspace = await _get_or_create_workspace(session.proposal_id, db)

    comment = Comment(
        workspace_id=workspace.id, item_ref=payload.item_ref,
        content=payload.content, guest_name=payload.guest_name,
    )
    db.add(comment)
    await db.commit()
    await db.refresh(comment)

    # Notification & Realtime Emit
    notification = VoteSessionNotification(
        session_id=session.id,
        notification_type="new_comment",
        message=f"{payload.guest_name} vừa thêm một bình luận",
        meta_data={"author_name": payload.guest_name}
    )
    db.add(notification)
    await db.commit()
    await db.refresh(notification)

    await sio.emit("new_comment", {
        "id": str(comment.id),
        "content": comment.content,
        "author_name": comment.guest_name,
        "notification": {
            "message": notification.message,
            "created_at": notification.created_at.isoformat(),
            "meta_data": notification.meta_data,
        }
    }, room=token)

    return CommentResponse(
        id=comment.id, item_ref=comment.item_ref, content=comment.content,
        author_name=comment.guest_name, created_at=comment.created_at,
    )


@router.get("/public/{token}/notifications", response_model=list[VoteSessionNotificationResponse])
async def list_public_notifications(token: str, db: AsyncSession = Depends(get_db)):
    """List notifications for this vote session."""
    session = await _get_session_or_404(token, db)
    
    result = await db.execute(
        select(VoteSessionNotification)
        .where(VoteSessionNotification.session_id == session.id)
        .order_by(VoteSessionNotification.created_at.desc())
        .limit(50)
    )
    notifications = result.scalars().all()
    
    return [
        VoteSessionNotificationResponse(
            id=n.id,
            notification_type=n.notification_type,
            message=n.message,
            meta_data=n.meta_data,
            created_at=n.created_at
        ) for n in notifications
    ]


# NOTE: /{proposal_id} MUST come AFTER all static-path routes like /public/{token}
# to avoid FastAPI matching "public" as a UUID proposal_id.
@router.get("/{proposal_id}", response_model=ProposalResponse)
async def get_proposal(
    proposal_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id))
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
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id)))
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    _require_editor(proposal, current_user)

    if proposal.status != "done":
        raise HTTPException(status_code=400, detail="Can only edit completed proposals")

    # Optimistic concurrency: the editor page has no field-level locking or
    # live merge (see PresenceBar/useWorkspace — real-time is presence/cursor
    # only, full operational-transform is a future phase per the code's own
    # comments). Without this check, a creator and co-editor who both have
    # the page open would silently overwrite each other's saves — whoever
    # PUTs last wins with zero warning. Compare at second resolution since
    # JSON round-tripping through the client drops sub-second precision.
    if payload.expected_updated_at and abs(
        (proposal.updated_at - payload.expected_updated_at).total_seconds()
    ) >= 1:
        raise HTTPException(
            status_code=409,
            detail="CONFLICT: Kế hoạch đã được người khác cập nhật. Vui lòng tải lại trước khi lưu tiếp.",
        )

    from app.services.ota import enrich_proposal_ota
    enriched_content = await enrich_proposal_ota(payload.content, proposal.input_matrix, db)
    proposal.content = enriched_content
    await db.commit()
    await db.refresh(proposal)

    # Best-effort: let any other tab open on this proposal's workspace know
    # fresh content is available, instead of leaving them to find out only
    # via a manual reload (see finding: page polls once at load and never
    # again after status="done").
    try:
        await sio.emit(
            "proposal_updated",
            {
                "workspace_id": str(proposal.id),
                "updated_by_user_id": str(current_user.id),
                "updated_by_name": current_user.full_name or current_user.email,
                "updated_at": proposal.updated_at.isoformat(),
            },
            room=str(proposal.id),
        )
    except Exception:
        logger.warning(f"Failed to broadcast proposal_updated for {proposal.id}", exc_info=True)

    return proposal


@router.patch("/{proposal_id}/checklist-progress", response_model=ProposalResponse)
async def update_checklist_progress(
    proposal_id: uuid.UUID,
    payload: ChecklistProgressUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Toggle a single checklist task's done state without re-running OTA enrichment."""
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id)))
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    _require_editor(proposal, current_user)

    if not proposal.content:
        raise HTTPException(status_code=400, detail="Proposal chưa có nội dung")

    content = dict(proposal.content)
    progress = dict(content.get("checklist_progress") or {})
    key = f"{payload.section_index}-{payload.task_index}"
    progress[key] = payload.done
    content["checklist_progress"] = progress
    proposal.content = content
    await db.commit()
    await db.refresh(proposal)
    return proposal


@router.post("/{proposal_id}/co-editor")
async def set_co_editor(
    proposal_id: uuid.UUID,
    payload: CoEditorSet,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Designate the single co-editor allowed to edit this plan alongside the creator. Creator only."""
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id)))
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if current_user.id != proposal.created_by:
        raise HTTPException(status_code=403, detail="Chỉ người tạo kế hoạch mới được chỉ định đồng biên tập")

    # Workspace collaboration (co-editor) is a Pro feature — Free orgs are
    # single-user by design (see /pricing: Free = "1 user", Pro = "10 users").
    org_res = await db.execute(select(Organization).where(Organization.id == current_user.org_id))
    org = org_res.scalar_one_or_none()
    if org and org.plan.value == "free":
        raise HTTPException(
            status_code=403,
            detail="PRO_FEATURE: Thêm đồng biên tập/cộng tác viên là tính năng của gói Pro. Vui lòng nâng cấp để mời thêm thành viên vào tổ chức.",
        )

    user_res = await db.execute(select(User).where(User.email == payload.email))
    co_editor = user_res.scalar_one_or_none()

    if co_editor and co_editor.org_id != current_user.org_id:
        # `email` is globally unique across the platform (one User row per
        # email), so an existing match from a DIFFERENT org can't simply be
        # attached here — that would hand a stranger from another org full
        # read/edit access to this org's proposal. The "existing user" path
        # below only makes sense for a user who already belongs to this org.
        raise HTTPException(
            status_code=400,
            detail="Email này đã thuộc về một tổ chức khác trên hệ thống. Vui lòng mời bằng email khác.",
        )

    new_invite_token: str | None = None
    if not co_editor:
        # Only counts against the cap when this actually adds a NEW member —
        # re-designating an existing org member as co-editor doesn't grow headcount.
        if org and org.plan.value == "pro":
            org_user_count = (await db.execute(
                select(func.count()).where(User.org_id == current_user.org_id)
            )).scalar_one()
            if org_user_count >= 10:
                raise HTTPException(
                    status_code=403,
                    detail="Tổ chức đã đạt giới hạn 10 thành viên của gói Pro.",
                )

        from app.core.security import hash_password
        import uuid
        new_invite_token = secrets.token_urlsafe(32)
        co_editor = User(
            org_id=current_user.org_id,
            email=payload.email,
            hashed_password=hash_password(str(uuid.uuid4())),
            full_name=payload.email,
            role="viewer",
            invite_token=new_invite_token,
        )
        db.add(co_editor)
        await db.flush()

    proposal.co_editor_id = co_editor.id
    proposal.co_editor_email = payload.email

    await db.commit()
    await db.refresh(proposal)

    # Send invitation email in the background to avoid blocking the event loop
    from app.services.email import send_invitation_email
    from app.core.config import get_settings as _get_settings
    _settings = _get_settings()
    proposal_path = f"/plan/draft?id={proposal.id}"
    inviter_name = current_user.full_name or current_user.email

    if new_invite_token:
        # Brand-new placeholder account — route through registration so the
        # invite token gets claimed (see auth.py:register) before landing on
        # the plan.
        import urllib.parse
        params = urllib.parse.urlencode({
            "email": payload.email,
            "invite_token": new_invite_token,
            "next": proposal_path,
        })
        proposal_link = f"{_settings.FRONTEND_URL}/register?{params}"
    else:
        proposal_link = f"{_settings.FRONTEND_URL}{proposal_path}"

    background_tasks.add_task(send_invitation_email, payload.email, inviter_name, proposal_link)

    return {
        "id": str(proposal.id),
        "created_by": str(proposal.created_by),
        "co_editor_id": str(proposal.co_editor_id),
        "co_editor_email": proposal.co_editor_email,
        "co_editor_name": co_editor.full_name,
        "status": proposal.status,
    }


@router.delete("/{proposal_id}/co-editor")
async def remove_co_editor(
    proposal_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Remove the designated co-editor. Creator only."""
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id)))
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if current_user.id != proposal.created_by:
        raise HTTPException(status_code=403, detail="Chỉ người tạo kế hoạch mới được gỡ đồng biên tập")

    proposal.co_editor_id = None
    proposal.co_editor_email = None
    await db.commit()
    await db.refresh(proposal)
    return {
        "id": str(proposal.id),
        "created_by": str(proposal.created_by),
        "co_editor_id": None,
        "co_editor_email": None,
        "co_editor_name": None,
        "status": proposal.status,
    }


@router.post("/{proposal_id}/share", response_model=VoteSessionResponse)
async def create_vote_session(
    proposal_id: uuid.UUID,
    payload: VoteSessionCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a public voting link for employees."""
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id)))
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    _require_editor(proposal, current_user)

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
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id)))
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


@router.get("/{proposal_id}/suggestions", response_model=list[VenueSuggestionItem])
async def list_proposal_suggestions(
    proposal_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Creator/co-editor view of all member-proposed venues, sorted by votes desc."""
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id)))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Proposal not found")

    sessions_res = await db.execute(select(VoteSession).where(VoteSession.proposal_id == proposal_id))
    session_ids = [s.id for s in sessions_res.scalars().all()]
    if not session_ids:
        return []

    suggestions_res = await db.execute(select(VenueSuggestion).where(VenueSuggestion.session_id.in_(session_ids)))
    suggestions = suggestions_res.scalars().all()

    items = []
    for s in suggestions:
        votes_res = await db.execute(select(VenueSuggestionVote.voter_name).where(VenueSuggestionVote.suggestion_id == s.id))
        voter_names = [v[0] for v in votes_res.all()]
        items.append(VenueSuggestionItem(
            id=s.id, venue_id=s.venue_id, venue_name=s.venue_name, note=s.note,
            suggested_by_name=s.suggested_by_name, vote_count=len(voter_names),
            voter_names=voter_names, created_at=s.created_at,
        ))
    items.sort(key=lambda i: i.vote_count, reverse=True)
    return items


@router.get("/{proposal_id}/comments", response_model=list[CommentResponse])
async def list_proposal_comments(
    proposal_id: uuid.UUID,
    item_ref: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Org-scoped read of the discussion thread, optionally filtered by item_ref."""
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id)))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Proposal not found")

    workspace = await _get_or_create_workspace(proposal_id, db)
    query = select(Comment).where(Comment.workspace_id == workspace.id)
    if item_ref:
        query = query.where(Comment.item_ref == item_ref)
    result = await db.execute(query.order_by(Comment.created_at.desc()))
    comments = result.scalars().all()

    author_ids = {c.user_id for c in comments if c.user_id}
    authors_by_id = {}
    if author_ids:
        users_res = await db.execute(select(User).where(User.id.in_(author_ids)))
        authors_by_id = {u.id: (u.full_name or u.email) for u in users_res.scalars().all()}

    return [
        CommentResponse(
            id=c.id, item_ref=c.item_ref, content=c.content,
            author_name=authors_by_id.get(c.user_id, c.guest_name or "áº¨n danh"),
            created_at=c.created_at,
        ) for c in comments
    ]


@router.post("/{proposal_id}/comments", response_model=CommentResponse, status_code=201)
async def add_proposal_comment(
    proposal_id: uuid.UUID,
    payload: CommentCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Post a comment on a plan item. Any org member who can view the plan may comment."""
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id)))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Proposal not found")

    workspace = await _get_or_create_workspace(proposal_id, db)
    comment = Comment(workspace_id=workspace.id, item_ref=payload.item_ref, content=payload.content, user_id=current_user.id)
    db.add(comment)
    await db.commit()
    await db.refresh(comment)

    author_name = current_user.full_name or current_user.email

    # Notification & Realtime Emit to all public vote sessions for this proposal
    sessions_res = await db.execute(select(VoteSession).where(VoteSession.proposal_id == proposal_id))
    sessions = sessions_res.scalars().all()
    for session in sessions:
        notification = VoteSessionNotification(
            session_id=session.id,
            notification_type="new_comment",
            message=f"{author_name} vừa thêm một bình luận",
            meta_data={"author_name": author_name}
        )
        db.add(notification)
        await db.commit()
        await db.refresh(notification)

        await sio.emit("new_comment", {
            "id": str(comment.id),
            "content": comment.content,
            "author_name": author_name,
            "notification": {
                "message": notification.message,
                "created_at": notification.created_at.isoformat(),
                "meta_data": notification.meta_data,
            }
        }, room=session.public_token)

    return CommentResponse(
        id=comment.id, item_ref=comment.item_ref, content=comment.content,
        author_name=author_name, created_at=comment.created_at,
    )



class AllocationRequest(BaseModel):
    bus_capacity: int = 45

@router.post("/{proposal_id}/allocate")
async def run_smart_allocation(
    proposal_id: uuid.UUID,
    req: AllocationRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Run AI Smart Allocation based on RSVP responses."""
    result = await db.execute(select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id)))
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    _require_editor(proposal, current_user)

    sessions_res = await db.execute(select(VoteSession).where(VoteSession.proposal_id == proposal_id))
    sessions = sessions_res.scalars().all()
    session_ids = [s.id for s in sessions]

    if not session_ids:
        raise HTTPException(status_code=400, detail="No votes to allocate")

    responses_res = await db.execute(
        select(VoteResponse).where(VoteResponse.session_id.in_(session_ids), VoteResponse.is_attending == True)
    )
    # Structured {name, gender} pairs — NOT a formatted string. Embedding gender
    # as free text like "Tên (Giới tính: Nam)" and later substring-matching
    # "Nam"/"Nữ" against the whole string is unreliable: a name that happens to
    # contain "Nam" (a very common Vietnamese given/middle name, e.g. "Nguyễn
    # Văn Nam") gets misclassified, and attendees with no gender on file don't
    # match either bucket and silently vanish from every room.
    attendees = [
        {"name": r.voter_name, "gender": r.gender or None}
        for r in responses_res.scalars().all()
    ]

    if not attendees:
        raise HTTPException(status_code=400, detail="No attendees confirmed")

    from app.services.ai.orchestrator import generate_smart_allocation
    allocation_result = await generate_smart_allocation(attendees, bus_capacity=req.bus_capacity)
    return allocation_result

@router.post("/{proposal_id}/upload-chart")
async def upload_tshirt_chart(
    proposal_id: uuid.UUID,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Upload a custom T-shirt sizing chart image."""
    result = await db.execute(
        select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id))
    )
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    _require_editor(proposal, current_user)

    data = await file.read()
    url = await upload_image(data, filename=file.filename, content_type=file.content_type)
    
    content = proposal.content or {}
    content["tshirt_chart"] = url
    proposal.content = content
    
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(proposal, "content")
    await db.commit()
    
    return {"tshirt_chart": url}

@router.get("/{proposal_id}/export")
async def export_proposal(
    proposal_id: uuid.UUID,
    format: str = "pdf",
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Export a generated proposal to PDF or DOCX."""
    result = await db.execute(
        select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id))
    )
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if not proposal.content or proposal.status != "done":
        raise HTTPException(status_code=400, detail="Proposal content not ready for export")

    # Check and reset monthly limits
    now = datetime.now(timezone.utc)
    if current_user.last_export_date:
        if (now.year > current_user.last_export_date.year) or (now.year == current_user.last_export_date.year and now.month > current_user.last_export_date.month):
            current_user.export_count = 0

    # Enforce export limits for free users
    from app.models.models import Organization
    org = await db.get(Organization, current_user.org_id)
    if org and org.plan.value == "free":
        if current_user.export_count >= 5:
            raise HTTPException(
                status_code=403, 
                detail="FREE_PLAN_LIMIT: Bạn đã đạt giới hạn 5 lần xuất file (PDF/Excel) cho tài khoản Free trong tháng này. Vui lòng nâng cấp lên gói Pro hoặc đợi đến tháng sau."
            )
        
        # Increment export count
        current_user.export_count += 1
        current_user.last_export_date = now
        db.add(current_user)
        await db.commit()

    if format.lower() == "pdf":
        try:
            file_stream = await export_to_pdf(proposal.content)
        except Exception as e:
            import traceback
            traceback.print_exc()
            raise HTTPException(status_code=500, detail=f"Export to pdf failed on server: {str(e)}")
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

class SmartModifyRequest(BaseModel):
    user_request: str

@router.post("/{proposal_id}/smart-modify")
async def smart_modify_proposal(
    proposal_id: uuid.UUID,
    req: SmartModifyRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Sửa đổi kế hoạch bằng AI Copilot."""
    result = await db.execute(
        select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id))
    )
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    _require_editor(proposal, current_user)

    if not proposal.content or proposal.status != "done":
        raise HTTPException(status_code=400, detail="Chỉ có thể sửa đổi khi kế hoạch đã tạo xong")

    from app.services.ai.orchestrator import modify_proposal_smart
    result_data = await modify_proposal_smart(proposal.content, req.user_request, proposal.input_matrix)
    
    # Save the updated proposal
    proposal.content = result_data["updated_proposal"]
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(proposal, "content")
    await db.commit()

    return result_data

@router.delete("/{proposal_id}", status_code=200)
async def delete_proposal(
    proposal_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a proposal."""
    result = await db.execute(
        select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id))
    )
    proposal = result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    _require_editor(proposal, current_user)

    await db.delete(proposal)
    await db.commit()
    return {"message": "Proposal deleted successfully"}

@router.post("/{proposal_id}/summarize-votes")
async def summarize_proposal_votes(
    proposal_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Summarize votes using AI for a given proposal"""
    # Verify owner/co-editor
    proposal_result = await db.execute(
        select(Proposal).where(Proposal.id == proposal_id, or_(Proposal.org_id == current_user.org_id, Proposal.created_by == current_user.id, Proposal.co_editor_id == current_user.id))
    )
    proposal = proposal_result.scalar_one_or_none()
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    _require_editor(proposal, current_user)

    # Get votes
    session_result = await db.execute(select(VoteSession).where(VoteSession.proposal_id == proposal_id))
    vote_session = session_result.scalars().first()
    if not vote_session:
        raise HTTPException(status_code=404, detail="No vote session found")

    # Get responses
    from sqlalchemy.orm import selectinload
    session_with_data_result = await db.execute(
        select(VoteSession).where(VoteSession.id == vote_session.id).options(selectinload(VoteSession.responses))
    )
    full_session = session_with_data_result.scalar_one()

    vote_data = []
    for resp in full_session.responses:
        vote_data.append({
            "voter_name": resp.voter_name,
            "voted_date": resp.voted_date,
            "feedback": resp.feedback,
            "venue_id": str(resp.venue_id) if resp.venue_id else None
        })

    from app.services.ai.orchestrator import summarize_votes
    summary = await summarize_votes(proposal.content, vote_data)
    return {"summary": summary}

