from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from talentscout.db.base import Base


class JobStatus(StrEnum):
    """Possible lifecycle states for a hiring job."""

    DRAFT = "draft"
    ACTIVE = "active"
    CLOSED = "closed"


class Job(Base):
    """A technical role that candidates can be screened against."""

    __tablename__ = "jobs"

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        default=uuid4,
    )
    workspace_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("guest_workspaces.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )
    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    # Retained only so existing values can be audited and migrated safely.
    # New onboarding and interview workflows must not use this legacy data.
    legacy_company_context: Mapped[str | None] = mapped_column(
        "company_context",
        Text,
        nullable=True,
    )
    status: Mapped[JobStatus] = mapped_column(
        String(20),
        default=JobStatus.DRAFT,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )
