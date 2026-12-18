"""ActionDraft schemas (Phase 6 uses these)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

DRAFT_TYPES = ("payment_reminder", "missing_document_request", "other")


class ActionDraftCreate(BaseModel):
    customer_name: str = Field(..., min_length=1, max_length=255)
    related_invoice_ids: list[int] = Field(default_factory=list)
    draft_type: str = Field(default="payment_reminder")
    reason: str | None = None
    draft_text: str = Field(..., min_length=1)


class ActionDraftResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_name: str
    related_invoice_ids: str | None
    draft_type: str
    reason: str | None
    draft_text: str
    status: str
    reviewed_at: datetime | None
    reviewed_by: str | None
    created_at: datetime
    updated_at: datetime
