"""Add subscriptions, AI usage, cached analyses, and billing webhook events.

Revision ID: 20261203_24
Revises: 20261102_23
"""
from alembic import op
import sqlalchemy as sa

revision = "20261203_24"
down_revision = "20261102_23"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "subscriptions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("plan", sa.String(20), nullable=False, server_default="free"),
        sa.Column("status", sa.String(30), nullable=False, server_default="active"),
        sa.Column("gateway", sa.String(30), nullable=True),
        sa.Column("gateway_subscription_id", sa.String(120), nullable=True),
        sa.Column("gateway_customer_id", sa.String(120), nullable=True),
        sa.Column("current_period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_at_period_end", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"), sa.UniqueConstraint("user_id"), sa.UniqueConstraint("gateway_subscription_id")
    )
    op.create_index(op.f("ix_subscriptions_user_id"), "subscriptions", ["user_id"])
    op.create_index(op.f("ix_subscriptions_gateway_subscription_id"), "subscriptions", ["gateway_subscription_id"])
    op.create_table(
        "usage_periods",
        sa.Column("id", sa.Uuid(), nullable=False), sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("ai_analyses_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"), sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "period_start", name="uq_usage_period_user_month")
    )
    op.create_index(op.f("ix_usage_periods_user_id"), "usage_periods", ["user_id"])
    op.create_table(
        "failure_analysis_records",
        sa.Column("id", sa.Uuid(), nullable=False), sa.Column("verification_result_id", sa.Uuid(), nullable=False),
        sa.Column("billed_user_id", sa.Uuid(), nullable=False), sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(30), nullable=False), sa.Column("model", sa.String(100), nullable=False),
        sa.Column("analysis", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["verification_result_id"], ["verification_results.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["billed_user_id"], ["users.id"], ondelete="CASCADE"), sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("verification_result_id", "input_hash", "provider", "model", name="uq_failure_analysis_cache")
    )
    op.create_index(op.f("ix_failure_analysis_records_verification_result_id"), "failure_analysis_records", ["verification_result_id"])
    op.create_index(op.f("ix_failure_analysis_records_billed_user_id"), "failure_analysis_records", ["billed_user_id"])
    op.create_table(
        "billing_webhook_events",
        sa.Column("id", sa.Uuid(), nullable=False), sa.Column("provider", sa.String(30), nullable=False),
        sa.Column("event_id", sa.String(160), nullable=False), sa.Column("event_type", sa.String(80), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="processed"), sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"), sa.UniqueConstraint("provider", "event_id", name="uq_billing_webhook_provider_event")
    )


def downgrade() -> None:
    op.drop_table("billing_webhook_events")
    op.drop_index(op.f("ix_failure_analysis_records_billed_user_id"), table_name="failure_analysis_records")
    op.drop_index(op.f("ix_failure_analysis_records_verification_result_id"), table_name="failure_analysis_records")
    op.drop_table("failure_analysis_records")
    op.drop_index(op.f("ix_usage_periods_user_id"), table_name="usage_periods")
    op.drop_table("usage_periods")
    op.drop_index(op.f("ix_subscriptions_gateway_subscription_id"), table_name="subscriptions")
    op.drop_index(op.f("ix_subscriptions_user_id"), table_name="subscriptions")
    op.drop_table("subscriptions")
