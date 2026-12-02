import hashlib
import json
import uuid
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentUser
from app.core.config import settings
from app.db.session import get_db
from app.models.billing_webhook_event import BillingWebhookEvent
from app.models.subscription import Subscription
from app.schemas.billing import (
    BillingSummary,
    CancelSubscriptionResponse,
    SubscribeResponse,
    WebhookResponse,
)
from app.services.billing_service import apply_subscription_event, verify_razorpay_signature
from app.services.quota_service import get_billing_summary

router = APIRouter(prefix="/billing")
DatabaseSession = Annotated[Session, Depends(get_db)]


@router.get("/summary", response_model=BillingSummary)
def billing_summary(current_user: CurrentUser, database_session: DatabaseSession) -> dict:
    return get_billing_summary(database_session, current_user.id)


@router.post("/subscribe", response_model=SubscribeResponse)
async def create_subscription(current_user: CurrentUser, database_session: DatabaseSession) -> dict:
    if not all((settings.razorpay_key_id, settings.razorpay_key_secret, settings.razorpay_plan_id)):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Razorpay billing is not configured")

    existing = database_session.scalar(select(Subscription).where(Subscription.user_id == current_user.id))
    if existing and existing.gateway_subscription_id and existing.status in {"created", "authenticated", "active"}:
        return {"subscription_id": existing.gateway_subscription_id, "key_id": settings.razorpay_key_id, "plan": "pro"}

    body = {
        "plan_id": settings.razorpay_plan_id,
        "total_count": 120,
        "quantity": 1,
        "customer_notify": 1,
        "notes": {"verigate_user_id": str(current_user.id), "verigate_email": current_user.email},
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                "https://api.razorpay.com/v1/subscriptions",
                json=body,
                auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
            )
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Unable to create payment subscription") from exc

    subscription = existing or Subscription(user_id=current_user.id)
    subscription.plan = "free"
    subscription.status = str(data.get("status") or "created")
    subscription.gateway = "razorpay"
    subscription.gateway_subscription_id = data["id"]
    database_session.add(subscription)
    database_session.commit()
    return {"subscription_id": data["id"], "key_id": settings.razorpay_key_id, "plan": "pro"}


@router.post("/sync", response_model=BillingSummary)
async def sync_subscription(current_user: CurrentUser, database_session: DatabaseSession) -> dict:
    """Reconcile the local plan with Razorpay without trusting the browser callback."""
    subscription = database_session.scalar(select(Subscription).where(Subscription.user_id == current_user.id))
    if not subscription or not subscription.gateway_subscription_id:
        return get_billing_summary(database_session, current_user.id)
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Razorpay billing is not configured")

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                f"https://api.razorpay.com/v1/subscriptions/{subscription.gateway_subscription_id}",
                auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
            )
        response.raise_for_status()
        entity = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Unable to verify payment subscription") from exc

    provider_status = str(entity.get("status") or "unknown")
    event_type = {
        "active": "subscription.activated",
        "halted": "subscription.halted",
        "cancelled": "subscription.cancelled",
    }.get(provider_status, "subscription.updated")
    apply_subscription_event(database_session, event_type=event_type, entity=entity)
    database_session.commit()
    return get_billing_summary(database_session, current_user.id)


@router.post("/cancel", response_model=CancelSubscriptionResponse)
async def cancel_subscription(current_user: CurrentUser, database_session: DatabaseSession) -> dict:
    subscription = database_session.scalar(select(Subscription).where(Subscription.user_id == current_user.id))
    if not subscription or not subscription.gateway_subscription_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active subscription not found")
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Razorpay billing is not configured")

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                f"https://api.razorpay.com/v1/subscriptions/{subscription.gateway_subscription_id}/cancel",
                json={"cancel_at_cycle_end": True},
                auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
            )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Unable to cancel payment subscription") from exc

    subscription.cancel_at_period_end = True
    database_session.commit()
    return {"status": "cancellation_scheduled", "cancel_at_period_end": True}


@router.post("/webhook", response_model=WebhookResponse)
async def razorpay_webhook(request: Request, database_session: DatabaseSession) -> dict:
    payload_bytes = await request.body()
    signature = request.headers.get("x-razorpay-signature")
    if not verify_razorpay_signature(payload_bytes, signature, settings.razorpay_webhook_secret):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Razorpay webhook signature")
    try:
        payload = json.loads(payload_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed webhook payload") from exc

    event_type = str(payload.get("event") or "unknown")
    event_id = request.headers.get("x-razorpay-event-id") or hashlib.sha256(payload_bytes).hexdigest()
    if database_session.scalar(
        select(BillingWebhookEvent).where(
            BillingWebhookEvent.provider == "razorpay", BillingWebhookEvent.event_id == event_id
        )
    ):
        return {"status": "duplicate", "duplicate": True}

    event = BillingWebhookEvent(provider="razorpay", event_id=event_id, event_type=event_type, payload=payload)
    database_session.add(event)
    entity = (((payload.get("payload") or {}).get("subscription") or {}).get("entity") or {})
    apply_subscription_event(database_session, event_type=event_type, entity=entity)
    try:
        database_session.commit()
    except IntegrityError:
        database_session.rollback()
        return {"status": "duplicate", "duplicate": True}
    return {"status": "processed", "duplicate": False}
