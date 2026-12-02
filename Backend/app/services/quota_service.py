import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.core.config import settings
from app.models.subscription import Subscription
from app.models.usage_period import UsagePeriod

PLAN_LIMITS: dict[str, int] = {"free": 10, "pro": 200}
ACTIVE_PRO_STATUSES = {"active", "authenticated", "created", "past_due"}


class QuotaExceededError(RuntimeError):
    def __init__(self, *, plan: str, limit: int, used: int, resets_at: datetime):
        super().__init__("Monthly AI analysis quota exceeded")
        self.plan = plan
        self.limit = limit
        self.used = used
        self.resets_at = resets_at

    def to_detail(self) -> dict:
        return {
            "code": "quota_exceeded",
            "message": str(self),
            "plan": self.plan,
            "limit": self.limit,
            "used": self.used,
            "resets_at": self.resets_at.isoformat(),
        }


def current_period(now: datetime | None = None) -> tuple[date, datetime]:
    now = now or datetime.now(UTC)
    start = date(now.year, now.month, 1)
    if now.month == 12:
        reset = datetime(now.year + 1, 1, 1, tzinfo=UTC)
    else:
        reset = datetime(now.year, now.month + 1, 1, tzinfo=UTC)
    return start, reset


def get_effective_plan(database_session: Session, user_id: uuid.UUID) -> tuple[str, Subscription | None]:
    subscription = database_session.scalar(select(Subscription).where(Subscription.user_id == user_id))
    if subscription and subscription.plan == "pro" and subscription.status in ACTIVE_PRO_STATUSES:
        return "pro", subscription
    return "free", subscription


def get_billing_summary(database_session: Session, user_id: uuid.UUID) -> dict:
    period_start, resets_at = current_period()
    plan, subscription = get_effective_plan(database_session, user_id)
    used = database_session.scalar(
        select(UsagePeriod.ai_analyses_used).where(
            UsagePeriod.user_id == user_id, UsagePeriod.period_start == period_start
        )
    ) or 0
    limit = PLAN_LIMITS[plan]
    return {
        "plan": plan,
        "status": subscription.status if subscription else "active",
        "test_mode": bool(settings.razorpay_key_id and settings.razorpay_key_id.startswith("rzp_test_")),
        "limit": limit,
        "used": int(used),
        "remaining": max(limit - int(used), 0),
        "period_start": period_start,
        "resets_at": resets_at,
        "current_period_end": subscription.current_period_end if subscription else None,
        "cancel_at_period_end": subscription.cancel_at_period_end if subscription else False,
        "gateway_subscription_id": subscription.gateway_subscription_id if subscription else None,
    }


def reserve_ai_analysis(database_session: Session, user_id: uuid.UUID) -> dict:
    summary = get_billing_summary(database_session, user_id)
    period_start = summary["period_start"]
    limit = summary["limit"]
    values = {"id": uuid.uuid4(), "user_id": user_id, "period_start": period_start, "ai_analyses_used": 1}
    dialect = database_session.get_bind().dialect.name
    if dialect == "postgresql":
        statement = postgresql_insert(UsagePeriod).values(**values)
    elif dialect == "sqlite":
        statement = sqlite_insert(UsagePeriod).values(**values)
    else:
        row = database_session.scalar(
            select(UsagePeriod).where(
                UsagePeriod.user_id == user_id, UsagePeriod.period_start == period_start
            ).with_for_update()
        )
        if row is None:
            row = UsagePeriod(**values)
            database_session.add(row)
        elif row.ai_analyses_used < limit:
            row.ai_analyses_used += 1
        else:
            raise QuotaExceededError(plan=summary["plan"], limit=limit, used=row.ai_analyses_used, resets_at=summary["resets_at"])
        database_session.commit()
        return get_billing_summary(database_session, user_id)

    statement = statement.on_conflict_do_update(
        index_elements=[UsagePeriod.user_id, UsagePeriod.period_start],
        set_={"ai_analyses_used": UsagePeriod.ai_analyses_used + 1, "updated_at": datetime.now(UTC)},
        where=UsagePeriod.ai_analyses_used < limit,
    ).returning(UsagePeriod.ai_analyses_used)
    used = database_session.execute(statement).scalar_one_or_none()
    if used is None:
        database_session.rollback()
        raise QuotaExceededError(
            plan=summary["plan"], limit=limit, used=summary["used"], resets_at=summary["resets_at"]
        )
    database_session.commit()
    summary["used"] = int(used)
    summary["remaining"] = max(limit - int(used), 0)
    return summary


def release_ai_analysis(database_session: Session, user_id: uuid.UUID) -> None:
    period_start, _ = current_period()
    database_session.execute(
        update(UsagePeriod)
        .where(
            UsagePeriod.user_id == user_id,
            UsagePeriod.period_start == period_start,
            UsagePeriod.ai_analyses_used > 0,
        )
        .values(ai_analyses_used=UsagePeriod.ai_analyses_used - 1, updated_at=datetime.now(UTC))
    )
    database_session.commit()
