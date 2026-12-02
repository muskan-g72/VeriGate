import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

PlanName = Literal["free", "pro"]


class BillingSummary(BaseModel):
    plan: PlanName
    status: str
    test_mode: bool = False
    limit: int
    used: int
    remaining: int
    period_start: date
    resets_at: datetime
    current_period_end: datetime | None = None
    cancel_at_period_end: bool = False
    gateway_subscription_id: str | None = None


class ManualPlanUpdate(BaseModel):
    plan: PlanName


class SubscribeResponse(BaseModel):
    subscription_id: str
    key_id: str
    plan: PlanName = "pro"


class CancelSubscriptionResponse(BaseModel):
    status: str
    cancel_at_period_end: bool


class WebhookResponse(BaseModel):
    status: str
    duplicate: bool = False


class QuotaExceededDetail(BaseModel):
    code: Literal["quota_exceeded"] = "quota_exceeded"
    plan: PlanName
    limit: int
    used: int
    resets_at: datetime
    message: str = Field(default="Monthly AI analysis quota exceeded")
