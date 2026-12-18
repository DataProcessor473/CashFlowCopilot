"""Document ORM model (architecture.md §5)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # invoice_id nullable: documents can be uploaded before linking (architecture.md §5)
    invoice_id: Mapped[int | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="RESTRICT"), nullable=True, index=True
    )

    # invoice / purchase_order / delivery_receipt / goods_receipt_note / other
    document_type: Mapped[str] = mapped_column(String(32), nullable=False, default="other")

    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # JSON text of OCR extraction (Phase 3)
    extraction_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    # pending / verified / rejected
    verification_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending"
    )

    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    def __repr__(self) -> str:
        return (
            f"<Document id={self.id} type={self.document_type} "
            f"invoice_id={self.invoice_id} status={self.verification_status}>"
        )
