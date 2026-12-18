"""PaymentAllocation ORM model.

A row links one PaymentTransaction to one Invoice with a status:
  - suggested  : candidate match, does NOT affect balances
  - confirmed  : confirmed allocation, affects invoice balance
  - rejected   : explicitly rejected by a human
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PaymentAllocation(Base):
    __tablename__ = "payment_allocations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    payment_transaction_id: Mapped[int] = mapped_column(
        ForeignKey("payment_transactions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    invoice_id: Mapped[int] = mapped_column(
        ForeignKey("invoices.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    allocated_amount_minor: Mapped[int] = mapped_column(Integer, nullable=False)

    # Recon metadata (architecture.md §5)
    match_method: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")
    match_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    match_reasons: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON text

    # suggested / confirmed / rejected
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="suggested", index=True)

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
            f"<PaymentAllocation id={self.id} payment={self.payment_transaction_id} "
            f"invoice={self.invoice_id} amount_minor={self.allocated_amount_minor} status={self.status}>"
        )
