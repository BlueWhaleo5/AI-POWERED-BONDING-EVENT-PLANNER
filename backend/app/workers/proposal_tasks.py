"""
Celery tasks for async AI Proposal Generation.

Queue: ai (isolated from embedding tasks to avoid resource contention)
Run worker: celery -A app.workers.celery_app worker -Q ai --loglevel=info
"""
import asyncio
import time
import uuid
from sqlalchemy import select

from app.workers.celery_app import celery_app
from app.db.session import AsyncSessionLocal
from app.models.models import Proposal


@celery_app.task(
    bind=True,
    max_retries=2,
    default_retry_delay=60,
    name="generate_proposal_task",
    queue="ai",
)
def generate_proposal_task(self, proposal_id: str) -> dict:
    """
    Celery task: fetch proposal input_matrix from DB → search venues → generate AI content.

    Dispatched immediately after proposal row is created (status='pending').
    Updates proposal.status to 'processing' → 'done' | 'failed'.
    """
    async def _run():
        start = time.time()

        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(Proposal).where(Proposal.id == uuid.UUID(proposal_id))
            )
            proposal = result.scalar_one_or_none()
            if not proposal:
                return {"error": f"Proposal {proposal_id} not found"}

            try:
                proposal.status = "processing"
                await db.commit()

                im = proposal.input_matrix

                # Step 1: Semantic venue search
                from app.services.venue.search import search_venues, VenueSearchRequest
                search_req = VenueSearchRequest(
                    query=im.get("soft_requirements") or " ".join(im.get("objectives", [])),
                    city=im.get("city", "Ho Chi Minh City"),
                    capacity=im.get("team_size"),
                    limit=5,
                )
                venues = await search_venues(search_req, db)
                venues_dicts = [v.venue.model_dump() for v in venues]

                # Step 2: AI generate proposal
                from app.schemas.schemas import InputMatrix
                from app.services.ai.orchestrator import generate_proposal
                input_obj = InputMatrix(**im)
                content = await generate_proposal(input_obj, venues_dicts)

                # Step 3: OTA Enrichment (Hotels & Resorts)
                from app.services.ota.liteapi import match_venue_to_hotel, get_hotel_rates, build_booking_link
                from app.models.models import Venue
                from datetime import datetime, timezone, timedelta

                event_date_str = im.get("event_date")
                duration = int(im.get("duration_days", 1))
                
                if event_date_str and "recommended_venues" in content:
                    try:
                        checkin_dt = datetime.strptime(event_date_str, "%Y-%m-%d")
                        checkout_dt = checkin_dt + timedelta(days=duration)
                        checkin = checkin_dt.strftime("%Y-%m-%d")
                        checkout = checkout_dt.strftime("%Y-%m-%d")
                    except ValueError:
                        checkin = None
                        checkout = None
                        
                    if checkin and checkout:
                        for rec_venue in content.get("recommended_venues", []):
                            vid = rec_venue.get("venue_id")
                            liteapi_id = None
                            
                            # Case 1: Venue exists in our DB
                            if vid and vid != "00000000-0000-0000-0000-000000000000":
                                try:
                                    v_res = await db.execute(select(Venue).where(Venue.id == uuid.UUID(vid)))
                                    venue = v_res.scalar_one_or_none()
                                    if venue:
                                        v_types = venue.venue_types or []
                                        if any(kw in vt.lower() for vt in v_types for kw in ["hotel", "resort", "homestay"]):
                                            if not venue.liteapi_hotel_id:
                                                match = await match_venue_to_hotel(venue.name, venue.latitude, venue.longitude)
                                                if match:
                                                    venue.liteapi_hotel_id = match.hotel_id
                                                    venue.ota_last_synced_at = datetime.now(timezone.utc)
                                                    await db.commit()
                                            liteapi_id = venue.liteapi_hotel_id
                                except Exception:
                                    pass
                                    
                            if liteapi_id:
                                # Check price for 1 standard room (2 adults)
                                rates = await get_hotel_rates([liteapi_id], checkin, checkout, adults=2)
                                if rates and rates[0].available:
                                    r = rates[0]
                                    rec_venue["ota_price"] = r.price_vnd
                                    rec_venue["ota_available"] = True
                                    rec_venue["booking_link"] = build_booking_link(
                                        r.hotel_id, rec_venue.get("venue_name", "Hotel"), checkin, checkout, adults=im.get("team_size", 2)
                                    )
                                    rec_venue["ota_source"] = "Booking.com"
                                    if r.booking_com_price_vnd:
                                        rec_venue["ota_retail_price"] = r.booking_com_price_vnd
                                else:
                                    rec_venue["ota_available"] = False
                                
                proposal.content = content
                proposal.status = "done"
                proposal.generation_time_seconds = round(time.time() - start, 2)

            except Exception as e:
                is_final_attempt = self.request.retries >= self.max_retries
                proposal.status = "failed" if is_final_attempt else "pending"
                proposal.error_message = str(e)
                await db.commit()
                raise

            await db.commit()
            return {"status": "done", "proposal_id": proposal_id}

    try:
        return asyncio.run(_run())
    except Exception as exc:
        try:
            raise self.retry(exc=exc)
        except self.MaxRetriesExceededError:
            return {"status": "failed", "proposal_id": proposal_id, "error": str(exc)}
