from celery import Celery
from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "bondai",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=[
        "app.workers.embedding_tasks",
        "app.workers.proposal_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Ho_Chi_Minh",
    enable_utc=True,
    task_acks_late=True,          # Re-queue on worker crash
    worker_prefetch_multiplier=1, # One task at a time per worker (embedding is heavy)
    # Named queues: isolate AI proposal generation from embedding tasks
    # Run with: celery -A app.workers.celery_app worker -Q ai --loglevel=info
    #       or: celery -A app.workers.celery_app worker -Q celery,ai --loglevel=info
    task_routes={
        "generate_proposal_task": {"queue": "ai"},
        "embed_and_index_venue": {"queue": "celery"},
    },
)
