import os

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import get_db, User, BillingEvent
from backend.auth import csrf_check

router = APIRouter(prefix="/api/billing", tags=["Billing"])


def _stripe():
    try:
        import stripe
    except ImportError as exc:
        raise HTTPException(503, "Billing support is not installed.") from exc
    secret = os.getenv("STRIPE_SECRET_KEY", "")
    if not secret:
        raise HTTPException(503, "CheezyT Pro checkout is not configured yet.")
    stripe.api_key = secret
    return stripe


def _current_user(request: Request, db: Session) -> User:
    user_id = request.session.get("user_id")
    user = db.get(User, user_id) if user_id else None
    if not user or request.session.get("sv", 0) != user.session_version:
        raise HTTPException(401, "Sign in to manage your plan.")
    return user


@router.get("/status")
async def billing_status(request: Request, db: Session = Depends(get_db)):
    user = _current_user(request, db)
    return {
        "plan": user.plan,
        "checkout_available": bool(os.getenv("STRIPE_SECRET_KEY") and os.getenv("STRIPE_PRICE_ID")),
        "portal_available": bool(user.stripe_customer_id and os.getenv("STRIPE_SECRET_KEY")),
        "price": "$2/month",
    }


@router.post("/checkout")
async def create_checkout(request: Request, db: Session = Depends(get_db)):
    csrf_check(request)
    user = _current_user(request, db)
    if user.plan == "pro":
        raise HTTPException(409, "This account already has Pro.")
    price_id = os.getenv("STRIPE_PRICE_ID", "")
    base_url = os.getenv("APP_BASE_URL", "").rstrip("/")
    if not price_id or not base_url:
        raise HTTPException(503, "Pro checkout is not configured. Ask the app owner to finish billing setup.")
    stripe = _stripe()
    try:
        configured_price = stripe.Price.retrieve(price_id)
    except Exception as exc:
        raise HTTPException(503, "The configured Pro price could not be verified.") from exc
    recurring = configured_price.get("recurring") if hasattr(configured_price, "get") else None
    if (
        not configured_price.get("active")
        or configured_price.get("unit_amount") != 200
        or configured_price.get("currency") != "usd"
        or not recurring
        or recurring.get("interval") != "month"
    ):
        raise HTTPException(503, "The configured Pro price must be exactly USD $2 per month.")
    params = {
        "mode": "subscription",
        "line_items": [{"price": price_id, "quantity": 1}],
        "success_url": base_url + "/?billing=success",
        "cancel_url": base_url + "/?billing=cancelled",
        "client_reference_id": str(user.id),
        "metadata": {"cheezyt_user_id": str(user.id)},
        "subscription_data": {"metadata": {"cheezyt_user_id": str(user.id)}},
        "allow_promotion_codes": False,
    }
    if user.stripe_customer_id:
        params["customer"] = user.stripe_customer_id
    elif user.email:
        params["customer_email"] = user.email
    try:
        session = stripe.checkout.Session.create(**params)
    except Exception as exc:
        raise HTTPException(502, "Could not start secure checkout. Check the billing configuration.") from exc
    if not session.url:
        raise HTTPException(502, "The billing provider did not return a checkout link.")
    return {"checkout_url": session.url}


@router.post("/portal")
async def create_portal(request: Request, db: Session = Depends(get_db)):
    csrf_check(request)
    user = _current_user(request, db)
    if not user.stripe_customer_id:
        raise HTTPException(409, "No billing account is linked to this CheezyT account.")
    base_url = os.getenv("APP_BASE_URL", "").rstrip("/")
    if not base_url:
        raise HTTPException(503, "Billing return URL is not configured.")
    stripe = _stripe()
    try:
        portal = stripe.billing_portal.Session.create(
            customer=user.stripe_customer_id,
            return_url=base_url + "/",
        )
    except Exception as exc:
        raise HTTPException(502, "Could not open billing management.") from exc
    return {"portal_url": portal.url}


@router.post("/webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    stripe = _stripe()
    secret = os.getenv("STRIPE_WEBHOOK_SECRET", "")
    signature = request.headers.get("stripe-signature", "")
    if not secret or not signature:
        raise HTTPException(503, "Billing webhook is not configured.")
    payload = await request.body()
    try:
        event = stripe.Webhook.construct_event(payload, signature, secret)
    except Exception as exc:
        raise HTTPException(400, "Invalid billing webhook signature.") from exc

    event_id = event.get("id")
    if not event_id:
        raise HTTPException(400, "Invalid billing event.")
    if db.scalar(select(BillingEvent).where(BillingEvent.event_id == event_id)):
        return {"received": True, "duplicate": True}

    event_type = event.get("type", "")
    obj = event.get("data", {}).get("object", {})
    user_id = (
        obj.get("metadata", {}).get("cheezyt_user_id")
        or obj.get("client_reference_id")
    )
    user = db.get(User, int(user_id)) if user_id and str(user_id).isdigit() else None

    if event_type in ("customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted"):
        subscription_user_id = obj.get("metadata", {}).get("cheezyt_user_id")
        user = db.get(User, int(subscription_user_id)) if subscription_user_id and str(subscription_user_id).isdigit() else user
        if user:
            status = obj.get("status", "")
            user.plan = "pro" if status in ("active", "trialing") else "free"
            user.stripe_customer_id = obj.get("customer") or user.stripe_customer_id
            user.stripe_subscription_id = obj.get("id") if event_type != "customer.subscription.deleted" else None
    elif event_type == "checkout.session.completed" and user:
        user.stripe_customer_id = obj.get("customer") or user.stripe_customer_id
        user.stripe_subscription_id = obj.get("subscription") or user.stripe_subscription_id
        # Pro is granted only by a signed subscription status event, not a browser redirect.
    elif event_type == "invoice.payment_failed" and user:
        # Keep entitlement unchanged during the provider's retry/grace period.
        pass

    db.add(BillingEvent(event_id=event_id, event_type=event_type))
    db.commit()
    return {"received": True}
