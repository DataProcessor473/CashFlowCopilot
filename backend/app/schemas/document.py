"""Document schemas (Phase 3 uses these)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

DOCUMENT_TYPES = (
    "invoice",
    "purchase_order",
    "delivery_receipt",
    "goods_receipt_note",
    "other",
)


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_id: int | None
    document_type: str
    file_path: str
    original_filename: str | None
    verification_status: str
    uploaded_at: datetime
