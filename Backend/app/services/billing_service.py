import hashlib
import hmac
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.subscription import Subscription


def verify_razorpay_signature(payload: bytes, signature: str | None, secret: str | None) -> bool:
    if not signature or not secret:
        return False
    expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def _from_unix(value: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(value), tz=UTC) if value else None
    except (TypeError, ValueError, OSError):
        return None


def apply_subscription_event(
    database_session: Session,
    *,
    event_type: str,
    entity: dict,
) -> Subscription | None:
    gateway_id = entity.get("id")
    subscription = None
    if gateway_id:
        subscription = database_session.scalar(
            select(Subscription).where(Subscription.gateway_subscription_id == str(gateway_id))
        )

    if subscription is None:
        raw_user_id = (entity.get("notes") or {}).get("verigate_user_id")
        try:
            user_id = uuid.UUID(str(raw_user_id))
        except (ValueError, TypeError, AttributeError):
            return None
        subscription = database_session.scalar(select(Subscription).where(Subscription.user_id == user_id))
        if subscription is None:
            subscription = Subscription(user_id=user_id)
            database_session.add(subscription)

    subscription.gateway = "razorpay"
    subscription.gateway_subscription_id = str(gateway_id) if gateway_id else subscription.gateway_subscription_id
    subscription.gateway_customer_id = entity.get("customer_id") or subscription.gateway_customer_id
    subscription.current_period_start = _from_unix(entity.get("current_start")) or subscription.current_period_start
    subscription.current_period_end = _from_unix(entity.get("current_end")) or subscription.current_period_end

    if event_type in {"subscription.activated", "subscription.charged"}:
        subscription.plan = "pro"
        subscription.status = "active"
        subscription.cancel_at_period_end = bool(entity.get("cancel_at_cycle_end", False))
    elif event_type == "subscription.halted":
        subscription.plan = "free"
        subscription.status = "halted"
    elif event_type == "subscription.cancelled":
        subscription.plan = "free"
        subscription.status = "cancelled"
        subscription.cancel_at_period_end = False
    else:
        subscription.status = str(entity.get("status") or subscription.status)

    return subscription
