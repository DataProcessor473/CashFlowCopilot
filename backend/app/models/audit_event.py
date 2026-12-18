"""AuditEvent ORM model — records important state-changing actions."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Who performed the action (for the MVP: 'system' or a free-form name)
    actor: Mapped[str] = mapped_column(String(128), nullable=False, default="system")

    # e.g. invoice.created, invoice.updated, invoice.archived, allocation.confirmed
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    # e.g. Invoice, PaymentAllocation, ActionDraft
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # JSON text of extra details
    details_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )

    def __repr__(self) -> str:
        return (
            f"<AuditEvent id={self.id} action={self.action!r} "
            f"entity={self.entity_type}#{self.entity_id}>"
        )
