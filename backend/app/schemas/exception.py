"""Exception API schemas — read-only exception reporting (Phase 3.5)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ExceptionItem(BaseModel):
    """One detected exception for operator review.

    Read-only representation. Never carries financial mutation instructions.
    """

    type: str = Field(
        ...,
        description=(
            "Exception type: missing_document | duplicate_invoice | "
            "po_amount_mismatch | overpayment_candidate | "
            "ambiguous_payment_match | unmatched_payment"
        ),
    )
    severity: str = Field(..., description="critical | warning | info")
    entity_type: str = Field(..., description="Invoice | PaymentTransaction")
    entity_id: int = Field(..., description="Primary key of the underlying record")

    title: str = Field(..., description="One-line human summary")
    detail: str = Field(..., description="Short factual explanation")
    suggested_action: str = Field(..., description="Suggested next step (neutral wording)")

    context: dict[str, Any] = Field(
        default_factory=dict,
        description="Type-specific structured data for frontend rendering",
    )


class ExceptionListResponse(BaseModel):
    """Response envelope for GET /api/exceptions."""

    items: list[ExceptionItem]
    total: int = Field(..., description="Total exceptions matching current filters")
    page: int = Field(..., description="1-based page number")
    page_size: int = Field(..., description="Rows per page")
    generated_at: datetime = Field(
        ...,
        description=(
            "Server-side timestamp when the exception list was computed. "
            "Exceptions are calculated on the fly — this indicates freshness."
        ),
    )
