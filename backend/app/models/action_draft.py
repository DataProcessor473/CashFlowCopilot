"""ActionDraft ORM model — reminder / dispute drafts awaiting human approval."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ActionDraft(Base):
    __tablename__ = "action_drafts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    customer_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)

    # JSON-encoded array of invoice ids, e.g. "[1, 2]"
    related_invoice_ids: Mapped[str | None] = mapped_column(Text, nullable=True)

    # payment_reminder / missing_document_request / other
    draft_type: Mapped[str] = mapped_column(String(32), nullable=False, default="payment_reminder")

    # Why the follow-up exists (deterministic reason, not LLM prose)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    draft_text: Mapped[str] = mapped_column(Text, nullable=False)

    # draft / approved / rejected
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft", index=True)

    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    def __repr__(self) -> str:
        return (
            f"<ActionDraft id={self.id} customer={self.customer_name!r} "
            f"type={self.draft_type} status={self.status}>"
        )
