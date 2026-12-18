"""Document schemas — Phase 4.

DOCUMENT_TYPES and VERIFICATION_STATUSES are the canonical allowed values
used across routes and services.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

DOCUMENT_TYPES = (
    "invoice",
    "purchase_order",
    "delivery_receipt",
    "goods_receipt_note",
    "other",
)

VERIFICATION_STATUSES = ("pending", "verified", "rejected")

EXTRACTION_STATUSES = (
    "pending",
    "unavailable",
    "unavailable_pdf",
    "extracted",
    "failed",
)


class DocumentResponse(BaseModel):
    """Document response — used by list, detail, upload, and update endpoints.

    `extraction_data` is populated only in the detail endpoint (GET by id).
    List responses, upload responses, and update responses set it to null.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_id: int | None
    document_type: str
    original_filename: str | None
    file_path: str
    extraction_status: str = Field(
        ...,
        description="pending | unavailable | unavailable_pdf | extracted | failed",
    )
    extraction_data: dict[str, Any] | None = Field(
        default=None,
        description="Parsed extraction_json — populated in detail endpoint only",
    )
    verification_status: str = Field(..., description="pending | verified | rejected")
    uploaded_at: datetime


class DocumentUpdate(BaseModel):
    """PATCH /api/documents/{id} payload — all fields optional.

    Semantics distinguished by `model_fields_set`:
      - invoice_id omitted               → no change
      - invoice_id: null                 → detach (set invoice_id = None)
      - invoice_id: <int>                → attach (validated to exist)
      - document_type: null              → 422 (invalid)
      - document_type: <valid string>    → reclassify
      - verification_status: null        → 422 (invalid)
      - verification_status: <valid>     → change status
    """

    invoice_id: int | None = None
    document_type: str | None = None
    verification_status: str | None = None
