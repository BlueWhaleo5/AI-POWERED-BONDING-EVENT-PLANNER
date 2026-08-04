"""
Celery tasks for async AI Proposal Generation.

Queue: ai (isolated from embedding tasks to avoid resource contention)
Run worker: celery -A app.workers.celery_app worker -Q ai --loglevel=info
"""
import asyncio
import logging
import time
import uuid
from sqlalchemy import select

from app.workers.celery_app import celery_app
from app.db.session import AsyncSessionLocal
from app.models.models import Proposal

logger = logging.getLogger(__name__)


class _ProposalNotFound(Exception):
    """Marker so the outer handler can fail fast instead of retrying — the
    row being gone isn't a transient error retrying would ever fix."""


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
                raise _ProposalNotFound(proposal_id)

            try:
                proposal.status = "processing"
                await db.commit()

                im = proposal.input_matrix

                # Step 1: Semantic venue search
                from app.services.venue.search import search_venues, VenueSearchRequest
                team_size = im.get("team_size") or 1
                budget_total = im.get("budget_total") or 0
                # Cap venue suggestions at the full per-person budget — a venue
                # priced above that alone would blow the entire budget before
                # transport/catering/activities get a cent. Venues with unknown
                # price aren't excluded (see search.py fallback), only ones
                # confirmed too expensive are filtered out here.
                budget_per_person = (budget_total / team_size) if (budget_total and team_size) else None

                from app.models.models import Organization
                org_res = await db.execute(select(Organization).where(Organization.id == proposal.org_id))
                org = org_res.scalar_one_or_none()
                use_rerank = not (org and org.plan.value == "free")

                search_req = VenueSearchRequest(
                    query=im.get("soft_requirements") or " ".join(im.get("objectives", [])),
                    city=im.get("city", "Ho Chi Minh City"),
                    capacity=im.get("team_size"),
                    max_price_per_person=budget_per_person,
                    use_rerank=use_rerank,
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
                from app.services.ota.liteapi import enrich_proposal_ota
                content = await enrich_proposal_ota(content, im, db)
                                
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
    except _ProposalNotFound:
        logger.error(f"generate_proposal_task: proposal {proposal_id} not found — giving up, no retry")
        return {"status": "failed", "proposal_id": proposal_id, "error": "proposal not found"}
    except Exception as exc:
        # Task.retry(exc=exc) re-raises `exc` itself once retries are
        # exhausted (it only raises MaxRetriesExceededError when `exc` is
        # omitted) — checking the retry count ourselves is what actually
        # distinguishes "reschedule" from "give up" here.
        if self.request.retries >= self.max_retries:
            logger.error(f"generate_proposal_task: proposal {proposal_id} failed after {self.max_retries} retries: {exc}")
            return {"status": "failed", "proposal_id": proposal_id, "error": str(exc)}
        raise self.retry(exc=exc)
