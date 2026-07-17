"""
Payments Router — BondAI
Stripe Checkout + Webhook integration.

Flow:
  1. Frontend calls POST /payments/checkout → gets Stripe Checkout URL
  2. User pays on Stripe → Stripe POSTs to POST /payments/webhook
  3. Webhook handler updates org plan/status in DB
  4. Frontend calls GET /payments/portal → gets Stripe Customer Portal URL

Supported events:
  - checkout.session.completed   → set plan=pro, status=active
  - customer.subscription.updated → sync status
  - customer.subscription.deleted → downgrade to free
"""
# stripe is imported lazily inside _get_stripe() so the server can start
# even when the package is not yet installed in the active virtualenv.
import logging
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import get_current_user
from app.db.session import get_db, AsyncSessionLocal
from app.models.models import User, Organization, OrgPlan

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(prefix="/payments", tags=["Payments"])


def _get_stripe():
    """Lazy-import and init stripe with secret key."""
    try:
        import stripe as _stripe
    except ImportError:
        raise HTTPException(
            status_code=503,
            detail="Thư viện stripe chưa được cài. Chạy: pip install stripe",
        )
    if not settings.STRIPE_SECRET_KEY or settings.STRIPE_SECRET_KEY.startswith("sk_test_..."):
        raise HTTPException(
            status_code=503,
            detail="Stripe chưa được cấu hình. Vui lòng liên hệ Admin.",
        )
    _stripe.api_key = settings.STRIPE_SECRET_KEY
    return _stripe


# ── Checkout Session ──────────────────────────────────────────────────────────

@router.post("/checkout", summary="Tạo Stripe Checkout Session cho gói Pro")
async def create_checkout_session(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Tạo Stripe Checkout Session.
    Returns: { checkout_url: "https://checkout.stripe.com/..." }
    Frontend redirect user tới checkout_url để thanh toán.
    """
    _stripe = _get_stripe()

    if not settings.STRIPE_PRICE_PRO_ID or settings.STRIPE_PRICE_PRO_ID.startswith("price_..."):
        raise HTTPException(status_code=503, detail="Stripe Price ID chưa được cấu hình.")

    # Fetch org to get/create Stripe customer
    org_res = await db.execute(select(Organization).where(Organization.id == current_user.org_id))
    org = org_res.scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=404, detail="Organization không tồn tại")

    # Check already subscribed
    if org.plan == OrgPlan.pro and org.subscription_status == "active":
        raise HTTPException(status_code=400, detail="Tổ chức của bạn đã đang dùng gói Pro.")

    # Reuse existing Stripe customer or create new one
    customer_id = org.stripe_customer_id
    if not customer_id:
        customer = _stripe.Customer.create(
            email=current_user.email,
            name=org.name,
            metadata={"org_id": str(org.id)},
        )
        customer_id = customer.id
        org.stripe_customer_id = customer_id
        await db.commit()

    # Determine success/cancel URLs from env (or default to localhost)
    base_url = "http://localhost:3000"
    session = _stripe.checkout.Session.create(
        customer=customer_id,
        line_items=[{"price": settings.STRIPE_PRICE_PRO_ID, "quantity": 1}],
        mode="subscription",
        success_url=f"{base_url}/profile?tab=subscription&success=1",
        cancel_url=f"{base_url}/pricing?canceled=1",
        metadata={"org_id": str(org.id)},
        subscription_data={
            "metadata": {"org_id": str(org.id)},
        },
    )

    return {"checkout_url": session.url}


# ── Customer Portal (cancel/upgrade) ─────────────────────────────────────────

@router.post("/portal", summary="Mở Stripe Customer Portal để quản lý gói")
async def create_portal_session(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Tạo link Stripe Customer Portal (quản lý hoá đơn, huỷ gói, đổi thẻ).
    Returns: { portal_url: "https://billing.stripe.com/..." }
    """
    _stripe = _get_stripe()

    org_res = await db.execute(select(Organization).where(Organization.id == current_user.org_id))
    org = org_res.scalar_one_or_none()

    if not org or not org.stripe_customer_id:
        raise HTTPException(status_code=400, detail="Chưa có thông tin thanh toán. Vui lòng đăng ký gói Pro trước.")

    base_url = "http://localhost:3000"
    portal = _stripe.billing_portal.Session.create(
        customer=org.stripe_customer_id,
        return_url=f"{base_url}/profile?tab=subscription",
    )

    return {"portal_url": portal.url}


# ── Webhook ───────────────────────────────────────────────────────────────────

@router.post("/webhook", summary="Stripe Webhook — xử lý events thanh toán")
async def stripe_webhook(request: Request):
    """
    Stripe sends events here. Verifies signature, then:
    - checkout.session.completed   → upgrade org to Pro
    - customer.subscription.updated → sync status/period
    - customer.subscription.deleted → downgrade to Free
    """
    _stripe = _get_stripe()

    payload = await request.body()
    sig_header = request.headers.get("stripe-signature", "")

    webhook_secret_configured = bool(settings.STRIPE_WEBHOOK_SECRET) and not settings.STRIPE_WEBHOOK_SECRET.startswith("whsec_...")

    if not webhook_secret_configured and settings.APP_ENV == "production":
        logger.error("Stripe webhook rejected: STRIPE_WEBHOOK_SECRET is not configured in production")
        raise HTTPException(status_code=503, detail="Webhook not configured")

    if not webhook_secret_configured:
        # Dev mode only (APP_ENV != "production"): skip signature verification
        try:
            event = _stripe.Event.construct_from(
                _stripe.util.convert_to_stripe_object(
                    _stripe.util.json.loads(payload)
                ),
                _stripe.api_key,
            )
        except Exception as e:
            logger.error(f"Stripe webhook parse error: {e}")
            raise HTTPException(status_code=400, detail=str(e))
    else:
        try:
            event = _stripe.Webhook.construct_event(
                payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
            )
        except _stripe.error.SignatureVerificationError as e:
            logger.warning(f"Stripe signature verification failed: {e}")
            raise HTTPException(status_code=400, detail="Invalid signature")

    await _handle_stripe_event(event)
    return JSONResponse({"received": True})


async def _handle_stripe_event(event) -> None:
    """Process a single Stripe event and update DB accordingly."""
    etype = event["type"]
    data = event["data"]["object"]

    async with AsyncSessionLocal() as db:
        if etype == "checkout.session.completed":
            org_id = data.get("metadata", {}).get("org_id")
            subscription_id = data.get("subscription")
            if not org_id:
                return

            org_res = await db.execute(
                select(Organization).where(Organization.id == org_id)
            )
            org = org_res.scalar_one_or_none()
            if not org:
                return

            # Fetch subscription details for period_end
            if subscription_id:
                import stripe as _s
                _s.api_key = settings.STRIPE_SECRET_KEY
                sub = _s.Subscription.retrieve(subscription_id)
                org.stripe_subscription_id = subscription_id
                org.current_period_end = datetime.fromtimestamp(
                    sub["current_period_end"], tz=timezone.utc
                )
                org.subscription_status = sub["status"]

            org.plan = OrgPlan.pro
            await db.commit()
            logger.info(f"Org {org_id} upgraded to Pro via checkout.session.completed")

        elif etype == "customer.subscription.updated":
            sub_id = data.get("id")
            status = data.get("status")
            period_end = data.get("current_period_end")
            org_id = data.get("metadata", {}).get("org_id")

            if not org_id:
                # Fallback: lookup by stripe_subscription_id
                org_res = await db.execute(
                    select(Organization).where(Organization.stripe_subscription_id == sub_id)
                )
            else:
                org_res = await db.execute(
                    select(Organization).where(Organization.id == org_id)
                )

            org = org_res.scalar_one_or_none()
            if not org:
                return

            org.subscription_status = status
            if period_end:
                org.current_period_end = datetime.fromtimestamp(period_end, tz=timezone.utc)

            # If subscription is active or trialing → Pro; else Free
            if status in ("active", "trialing"):
                org.plan = OrgPlan.pro
            else:
                org.plan = OrgPlan.free

            await db.commit()
            logger.info(f"Org {org.id} subscription updated: status={status}")

        elif etype == "customer.subscription.deleted":
            sub_id = data.get("id")
            org_id = data.get("metadata", {}).get("org_id")

            if org_id:
                org_res = await db.execute(
                    select(Organization).where(Organization.id == org_id)
                )
            else:
                org_res = await db.execute(
                    select(Organization).where(Organization.stripe_subscription_id == sub_id)
                )

            org = org_res.scalar_one_or_none()
            if not org:
                return

            org.plan = OrgPlan.free
            org.subscription_status = "canceled"
            org.stripe_subscription_id = None
            org.current_period_end = None
            await db.commit()
            logger.info(f"Org {org.id} downgraded to Free (subscription deleted)")

        else:
            logger.debug(f"Stripe event ignored: {etype}")


# ── Subscription Status ───────────────────────────────────────────────────────

@router.get("/status", summary="Lấy trạng thái gói hiện tại của org")
async def get_subscription_status(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Trả về thông tin gói hiện tại của organization."""
    org_res = await db.execute(select(Organization).where(Organization.id == current_user.org_id))
    org = org_res.scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=404, detail="Organization không tồn tại")

    return {
        "plan": org.plan.value,
        "subscription_status": org.subscription_status,
        "current_period_end": org.current_period_end.isoformat() if org.current_period_end else None,
        "stripe_customer_id": bool(org.stripe_customer_id),  # mask actual ID
        "publishable_key": settings.STRIPE_PUBLISHABLE_KEY if settings.STRIPE_PUBLISHABLE_KEY else None,
    }
