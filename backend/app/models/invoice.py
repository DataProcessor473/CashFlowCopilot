"""Invoice ORM model (architecture.md §5)."""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    invoice_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    customer_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    customer_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)

    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")

    # Money stored as integer minor units (paise). Never float (rules.md §3.2).
    total_amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)

    purchase_order_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    purchase_order_amount_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)

    document_path: Mapped[str | None] = mapped_column(String(512), nullable=True)

    # Extraction/review state (OCR workflow — Phase 3)
    extraction_status: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    review_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unreviewed")

    # Where the record came from (R15)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")

    # Soft-archive (R-decision: never hard-delete financial history)
    is_draft: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    # Optional free-form notes
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:
        return f"<Invoice id={self.id} number={self.invoice_number!r} customer={self.customer_name!r}>"
