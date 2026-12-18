"""Reconciliation schemas for Sub-steps 3.3 (suggestions) and 3.4 (confirm/allocate)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class SuggestRequest(BaseModel):
    """POST /api/reconciliation/suggest body.

    - `payment_id` present -> process only that payment.
    - empty body           -> process all eligible unallocated incoming payments.
    """

    payment_id: int | None = None


class SuggestionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    payment_transaction_id: int
    invoice_id: int
    allocated_amount: str
    match_method: str
    match_score: int | None
    match_reasons: str | None
    status: str
    reviewed_at: datetime | None
    reviewed_by: str | None
    created_at: datetime
    updated_at: datetime


class SuggestResponse(BaseModel):
    processed_payments: int
    created_suggestions: int
    skipped_payments: int
    suggestions: list[SuggestionResponse]


# ---- Sub-step 3.4 ----
# ---- Manual allocation request ----


class AllocateRequest(BaseModel):
    """POST /api/reconciliation/allocate body.

    `amount` is optional. If omitted, the endpoint proposes
    `min(payment_unallocated, invoice_outstanding)`.
    """

    payment_id: int
    invoice_id: int
    amount: Decimal | None = Field(default=None, gt=0)


# ---- Invoice snapshot embedded in confirm/allocate responses ----


class InvoiceSnapshot(BaseModel):
    """Compact invoice view returned after a confirm/allocate."""

    id: int
    invoice_number: str
    customer_name: str
    currency: str
    total_amount: str
    paid_amount: str
    outstanding_amount: str
    status: str


class ConfirmResponse(BaseModel):
    """Response for POST /confirm/{id} and POST /allocate."""

    allocation: SuggestionResponse
    invoice: InvoiceSnapshot
