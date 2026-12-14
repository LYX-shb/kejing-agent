from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class RuleVersion(Base):
    __tablename__ = "rule_versions"
    __table_args__ = (
        UniqueConstraint("source_release_id", "rules_revision"),
        CheckConstraint("review_status IN ('pending','approved','rejected')", name="review_status"),
        CheckConstraint(
            "(review_status = 'pending' AND reviewed_by IS NULL AND reviewed_at IS NULL) OR "
            "(review_status <> 'pending' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="review_state",
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    source_release_id: Mapped[UUID] = mapped_column(ForeignKey("source_releases.id"))
    scope_key: Mapped[str] = mapped_column(String(64), index=True)
    rules_revision: Mapped[str] = mapped_column(String(32))
    content_sha256: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONB)
    review_status: Mapped[str] = mapped_column(
        String(16), default="pending", server_default="pending"
    )
    review_note: Mapped[str | None] = mapped_column(String(1000))
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RulePointer(Base):
    __tablename__ = "rule_pointers"
    __table_args__ = (CheckConstraint("generation >= 0", name="generation"),)
    scope_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    rule_version_id: Mapped[UUID | None] = mapped_column(ForeignKey("rule_versions.id"))
    generation: Mapped[int] = mapped_column(default=0, server_default="0")


class RuleEvent(Base):
    __tablename__ = "rule_events"
    __table_args__ = (
        UniqueConstraint("scope_key", "generation"),
        CheckConstraint("action IN ('activate','rollback')", name="action"),
        CheckConstraint("generation > 0", name="generation"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    scope_key: Mapped[str] = mapped_column(String(64), index=True)
    generation: Mapped[int]
    rule_version_id: Mapped[UUID] = mapped_column(ForeignKey("rule_versions.id"))
    previous_rule_version_id: Mapped[UUID | None] = mapped_column(ForeignKey("rule_versions.id"))
    action: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(1000))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
