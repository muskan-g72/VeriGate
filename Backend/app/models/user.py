import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.audit_log import AuditLog
    from app.models.issue import Issue
    from app.models.password_reset_token import PasswordResetToken
    from app.models.oauth_account import OAuthAccount
    from app.models.project import Project
    from app.models.project_member import ProjectMember
    from app.models.team_member import TeamMember
    from app.models.verification_run import VerificationRun
    from app.models.subscription import Subscription
    from app.models.usage_period import UsagePeriod


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )
    email: Mapped[str] = mapped_column(
        String(320),
        unique=True,
        index=True,
        nullable=False,
    )
    password_hash: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    full_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default="true",
        nullable=False,
    )
    system_role: Mapped[str] = mapped_column(
        String(20),
        default="user",
        server_default="user",
        nullable=False,
    )

    @property
    def role(self) -> str:
        return self.system_role

    @role.setter
    def role(self, value: str) -> None:
        self.system_role = value
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    projects: Mapped[list["Project"]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
    )
    verification_runs: Mapped[list["VerificationRun"]] = relationship(
        back_populates="created_by",
    )
    reported_issues: Mapped[list["Issue"]] = relationship(
        back_populates="reported_by",
        foreign_keys="Issue.reported_by_id",
    )
    assigned_issues: Mapped[list["Issue"]] = relationship(
        back_populates="assigned_to",
        foreign_keys="Issue.assigned_to_id",
    )
    project_memberships: Mapped[list["ProjectMember"]] = relationship(
        back_populates="user",
    )
    team_memberships: Mapped[list["TeamMember"]] = relationship(
        back_populates="user",
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="user",
    )
    password_reset_tokens: Mapped[list["PasswordResetToken"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )
    oauth_accounts: Mapped[list["OAuthAccount"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    subscription: Mapped["Subscription | None"] = relationship(
        back_populates="user", cascade="all, delete-orphan", uselist=False
    )
    usage_periods: Mapped[list["UsagePeriod"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

