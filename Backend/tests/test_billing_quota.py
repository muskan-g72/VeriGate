import hashlib
import hmac
import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import hash_password
from app.db.base import Base
from app.models.subscription import Subscription
from app.models.usage_period import UsagePeriod
from app.models.user import User
from app.services.quota_service import QuotaExceededError, current_period, reserve_ai_analysis


def register_and_login(client: TestClient, email: str, role: str = "user") -> tuple[dict[str, str], dict]:
    password = "StrongPassword123!"
    registered = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Billing User", "role": role},
    )
    assert registered.status_code == 201
    login = client.post("/api/v1/auth/login", data={"username": email, "password": password})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}, registered.json()


def test_default_summary_and_admin_manual_plan_flip(client: TestClient) -> None:
    user_headers, user = register_and_login(client, "billing.user@example.com")
    admin_headers, _ = register_and_login(client, "billing.admin@example.com", role="admin")

    summary = client.get("/api/v1/billing/summary", headers=user_headers)
    assert summary.status_code == 200
    assert summary.json()["plan"] == "free"
    assert summary.json()["limit"] == 10

    changed = client.patch(
        f"/api/v1/admin/users/{user['id']}/plan", headers=admin_headers, json={"plan": "pro"}
    )
    assert changed.status_code == 200
    assert changed.json()["plan"] == "pro"
    assert changed.json()["limit"] == 200


def test_atomic_free_quota_stops_at_limit(client: TestClient, db_session: Session) -> None:
    user = User(
        email="quota.atomic@example.com", password_hash=hash_password("StrongPassword123!"), system_role="user"
    )
    db_session.add(user)
    db_session.commit()
    for expected in range(1, 11):
        assert reserve_ai_analysis(db_session, user.id)["used"] == expected
    with pytest.raises(QuotaExceededError):
        reserve_ai_analysis(db_session, user.id)


def test_razorpay_webhook_signature_and_idempotency(client: TestClient) -> None:
    headers, user = register_and_login(client, "webhook.billing@example.com")
    payload = {
        "event": "subscription.activated",
        "payload": {"subscription": {"entity": {
            "id": "sub_test_verigate", "status": "active",
            "notes": {"verigate_user_id": user["id"]},
            "current_start": 1796083200, "current_end": 1798761600,
        }}},
    }
    raw = json.dumps(payload, separators=(",", ":")).encode()
    secret = "razorpay-test-secret"
    signature = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    with patch("app.api.routes.billing.settings.razorpay_webhook_secret", secret):
        rejected = client.post("/api/v1/billing/webhook", content=raw, headers={"x-razorpay-signature": "bad"})
        assert rejected.status_code == 401
        accepted = client.post(
            "/api/v1/billing/webhook", content=raw,
            headers={"x-razorpay-signature": signature, "x-razorpay-event-id": "evt_verigate_1"},
        )
        duplicate = client.post(
            "/api/v1/billing/webhook", content=raw,
            headers={"x-razorpay-signature": signature, "x-razorpay-event-id": "evt_verigate_1"},
        )
    assert accepted.status_code == 200
    assert accepted.json() == {"status": "processed", "duplicate": False}
    assert duplicate.json() == {"status": "duplicate", "duplicate": True}
    assert client.get("/api/v1/billing/summary", headers=headers).json()["plan"] == "pro"


def test_halted_webhook_downgrades_plan(client: TestClient) -> None:
    headers, user = register_and_login(client, "halted.billing@example.com")
    secret = "razorpay-test-secret"

    def deliver(event: str, event_id: str) -> None:
        payload = {"event": event, "payload": {"subscription": {"entity": {
            "id": "sub_halted_verigate", "notes": {"verigate_user_id": user["id"]}
        }}}}
        raw = json.dumps(payload, separators=(",", ":")).encode()
        signature = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        response = client.post(
            "/api/v1/billing/webhook", content=raw,
            headers={"x-razorpay-signature": signature, "x-razorpay-event-id": event_id},
        )
        assert response.status_code == 200

    with patch("app.api.routes.billing.settings.razorpay_webhook_secret", secret):
        deliver("subscription.activated", "evt_active")
        assert client.get("/api/v1/billing/summary", headers=headers).json()["plan"] == "pro"
        deliver("subscription.halted", "evt_halted")
    assert client.get("/api/v1/billing/summary", headers=headers).json()["plan"] == "free"


def test_sync_only_upgrades_provider_active_subscription(client: TestClient, db_session: Session) -> None:
    headers, user_data = register_and_login(client, "sync.billing@example.com")
    user_id = uuid.UUID(user_data["id"])
    db_session.add(Subscription(
        user_id=user_id,
        plan="free",
        status="authenticated",
        gateway="razorpay",
        gateway_subscription_id="sub_sync_verigate",
    ))
    db_session.commit()

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "id": "sub_sync_verigate",
                "status": "active",
                "notes": {"verigate_user_id": str(user_id)},
                "current_start": 1796083200,
                "current_end": 1798761600,
            }

    fake_client = AsyncMock()
    fake_client.get.return_value = FakeResponse()
    fake_context = AsyncMock()
    fake_context.__aenter__.return_value = fake_client
    with (
        patch("app.api.routes.billing.settings.razorpay_key_id", "rzp_test_key"),
        patch("app.api.routes.billing.settings.razorpay_key_secret", "test_secret"),
        patch("app.api.routes.billing.httpx.AsyncClient", return_value=fake_context),
    ):
        synced = client.post("/api/v1/billing/sync", headers=headers)

    assert synced.status_code == 200
    assert synced.json()["plan"] == "pro"
    assert synced.json()["status"] == "active"


def test_sync_does_not_upgrade_authenticated_mandate(client: TestClient, db_session: Session) -> None:
    headers, user_data = register_and_login(client, "mandate.billing@example.com")
    user_id = uuid.UUID(user_data["id"])
    db_session.add(Subscription(
        user_id=user_id,
        plan="free",
        status="created",
        gateway="razorpay",
        gateway_subscription_id="sub_authenticated_verigate",
    ))
    db_session.commit()

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "id": "sub_authenticated_verigate",
                "status": "authenticated",
                "notes": {"verigate_user_id": str(user_id)},
            }

    fake_client = AsyncMock()
    fake_client.get.return_value = FakeResponse()
    fake_context = AsyncMock()
    fake_context.__aenter__.return_value = fake_client
    with (
        patch("app.api.routes.billing.settings.razorpay_key_id", "rzp_test_key"),
        patch("app.api.routes.billing.settings.razorpay_key_secret", "test_secret"),
        patch("app.api.routes.billing.httpx.AsyncClient", return_value=fake_context),
    ):
        synced = client.post("/api/v1/billing/sync", headers=headers)

    assert synced.status_code == 200
    assert synced.json()["plan"] == "free"
    assert synced.json()["status"] == "authenticated"


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="Set TEST_POSTGRES_URL for the PostgreSQL race test")
def test_postgres_concurrent_reservations_never_exceed_limit() -> None:
    engine = create_engine(os.environ["TEST_POSTGRES_URL"], pool_pre_ping=True)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as database_session:
        user = User(
            email=f"quota-race-{uuid.uuid4()}@example.com",
            password_hash=hash_password("StrongPassword123!"), system_role="user",
        )
        database_session.add(user); database_session.commit(); user_id = user.id

    def reserve() -> bool:
        with sessions() as database_session:
            try:
                reserve_ai_analysis(database_session, user_id); return True
            except QuotaExceededError:
                return False

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda _: reserve(), range(25)))
    with sessions() as database_session:
        period_start, _ = current_period()
        used = database_session.scalar(select(UsagePeriod.ai_analyses_used).where(
            UsagePeriod.user_id == user_id, UsagePeriod.period_start == period_start
        ))
        database_session.delete(database_session.get(User, user_id)); database_session.commit()
    assert sum(results) == 10
    assert used == 10
