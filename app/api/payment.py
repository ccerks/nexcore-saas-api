import logging
from fastapi import APIRouter, Request, HTTPException, Header, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text
import stripe

from app.core.config import settings
from app.db.session import get_db
from app.services.tenant import TenantService
from app.api.deps import get_current_user
from app.models.user import User
from app.schemas.payment import CheckoutSessionRequest, CheckoutSessionResponse
from app.services.stripe_service import StripeService
from app.services.discord import DiscordService
from app.core.idempotency import IdempotentRoute

logger = logging.getLogger(__name__)

router = APIRouter(route_class=IdempotentRoute)


@router.post(
    "/webhook",
    summary="Stripe Billing Webhook Listener",
    responses={
        400: {"description": "Invalid cryptographic signature or malformed payload."}
    }
)
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(None, alias="Stripe-Signature"),
    db: Session = Depends(get_db)
):
    """
    Stripe Webhook endpoint handling billing lifecycle events.
    Authenticates via Stripe HMAC signature (Stripe-Signature header) and performs
    idempotent tenant updates in the 'public' schema.
    """
    if not stripe_signature:
        raise HTTPException(status_code=400, detail="Missing Stripe signature header")

    if not settings.STRIPE_WEBHOOK_SECRET:
        logger.error("STRIPE_WEBHOOK_SECRET is not configured.")
        raise HTTPException(status_code=500, detail="Webhook endpoint is not configured.")

    payload = await request.body()

    try:
        event = stripe.Webhook.construct_event(
            payload=payload,
            sig_header=stripe_signature,
            secret=settings.STRIPE_WEBHOOK_SECRET
        )
    except stripe.error.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="Invalid cryptographic signature")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid payload format")

    event_type = event.get("type")

    db.execute(text('SET search_path TO "public"'))

    if event_type == "checkout.session.completed":
        session = event["data"]["object"]
        tenant_id = session.get("client_reference_id")
        stripe_subscription_id = session.get("subscription")

        if not tenant_id:
            DiscordService.send_alert(
                "[WARNING] checkout.session.completed: missing client_reference_id — tenant could not be resolved."
            )
            return {"status": "ignored", "reason": "missing client_reference_id"}

        tenant = TenantService.activate_subscription(
            db=db,
            tenant_id=tenant_id,
            stripe_subscription_id=stripe_subscription_id
        )

        if tenant:
            DiscordService.send_alert(
                f"[SUBSCRIPTION ACTIVATED]\n"
                f"Tenant: {tenant.name} ({tenant.slug})\n"
                f"Subscription ID: {stripe_subscription_id}"
            )
        else:
            DiscordService.send_alert(
                f"[WARNING] checkout.session.completed: tenant ID {tenant_id} not found in database."
            )

    elif event_type == "invoice.payment_succeeded":
        invoice = event["data"]["object"]
        stripe_customer_id = invoice.get("customer")

        tenant = TenantService.reactivate(db=db, stripe_customer_id=stripe_customer_id)

        if tenant:
            DiscordService.send_alert(
                f"[PAYMENT SUCCEEDED]\n"
                f"Tenant: {tenant.name} ({tenant.slug})\n"
                f"Amount: ${invoice.get('amount_paid', 0) / 100:.2f} {invoice.get('currency', 'usd').upper()}"
            )

    elif event_type == "invoice.payment_failed":
        invoice = event["data"]["object"]
        stripe_customer_id = invoice.get("customer")

        tenant = TenantService.suspend(db=db, stripe_customer_id=stripe_customer_id)

        if tenant:
            DiscordService.send_alert(
                f"[PAYMENT FAILED - TENANT SUSPENDED]\n"
                f"Tenant: {tenant.name} ({tenant.slug})\n"
                f"Action required: customer must update payment method."
            )
        else:
            DiscordService.send_alert(
                f"[WARNING] invoice.payment_failed: Stripe customer {stripe_customer_id} not found in database."
            )

    elif event_type == "customer.subscription.updated":
        subscription = event["data"]["object"]
        stripe_customer_id = subscription.get("customer")
        new_status = subscription.get("status")

        if new_status in ("past_due", "unpaid", "paused"):
            tenant = TenantService.suspend(db=db, stripe_customer_id=stripe_customer_id)
            if tenant:
                DiscordService.send_alert(
                    f"[SUBSCRIPTION SUSPENDED]\n"
                    f"Tenant: {tenant.name} ({tenant.slug})\n"
                    f"New Status: {new_status}"
                )
        elif new_status == "active":
            tenant = TenantService.reactivate(db=db, stripe_customer_id=stripe_customer_id)
            if tenant:
                DiscordService.send_alert(
                    f"[SUBSCRIPTION REACTIVATED]\n"
                    f"Tenant: {tenant.name} ({tenant.slug})\n"
                    f"Status: {new_status}"
                )

    elif event_type in ("customer.subscription.deleted", "customer.deleted"):
        obj = event["data"]["object"]
        stripe_customer_id = (
            obj.get("customer")
            if event_type == "customer.subscription.deleted"
            else obj.get("id")
        )

        tenant = TenantService.clear_subscription(db=db, stripe_customer_id=stripe_customer_id)

        if tenant:
            DiscordService.send_alert(
                f"[SUBSCRIPTION CANCELLED]\n"
                f"Tenant: {tenant.name} ({tenant.slug})\n"
                f"Event: {event_type}"
            )

    else:
        logger.info("Acknowledged unhandled Stripe webhook event: %s", event_type)

    return {"status": "success"}


@router.post(
    "/checkout", 
    response_model=CheckoutSessionResponse,
    summary="Generate Stripe Checkout URL",
    responses={
        400: {"description": "Invalid Price ID or Checkout Generation Failed."}
    }
)
def create_checkout(
    request: CheckoutSessionRequest,
    current_user: User = Depends(get_current_user)
):
    """
    Generates a secure Stripe Checkout URL for the current tenant.
    """
    try:
        checkout_url = StripeService.create_checkout_session(
            tenant_id=str(current_user.tenant_id),
            price_id=request.price_id,
            success_url=request.success_url,
            cancel_url=request.cancel_url
        )
        return CheckoutSessionResponse(checkout_url=checkout_url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
