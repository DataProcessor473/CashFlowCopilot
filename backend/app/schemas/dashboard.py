"""Dashboard API schemas — Phase 5.

READ-ONLY aggregation endpoint. All monetary fields are Decimal strings
representing INR (or the single currency present in the database).

CURRENCY HANDLING:
- When the database contains records in a single currency, `currency` = that
  currency (e.g. "INR") and all monetary fields hold Decimal strings.
- When active records span multiple currencies, `currency` = "MIXED" and all
  monetary fields are `null` to prevent financially incorrect sums. Counts
  remain valid. `currency_warning` explains the situation.

All monetary values use integer paise internally and are formatted via
app.core.money.fmt() at the API boundary.
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


# ---------- Invoice aggregates ----------


class StatusBucket(BaseModel):
    """One status bucket (paid / partially_paid / unpaid / overdue / draft)."""

    count: int = Field(..., description="Number of invoices in this bucket")
    amount: str | None = Field(
        ...,
        description=(
            "Bucket-specific total. Meaning varies by bucket: "
            "paid = total invoice amount; partially_paid = outstanding amount; "
            "unpaid = total invoice amount; overdue = outstanding amount; "
            "draft = total invoice amount. `null` when currency is MIXED."
        ),
    )


class InvoiceStatusCounts(BaseModel):
    paid: StatusBucket
    partially_paid: StatusBucket
    unpaid: StatusBucket
    overdue: StatusBucket
    draft: StatusBucket


class InvoicesSummary(BaseModel):
    """Active invoice aggregates (excludes archived).

    Top-level monetary fields include only ACTIVE, NON-DRAFT invoices.
    Draft invoices appear only in `by_status.draft` for visibility.
    """

    total_count: int = Field(
        ..., description="Active non-draft invoice count (excludes archived and drafts)"
    )
    total_invoiced: str | None = Field(
        None, description="Sum of total_amount_minor across active non-draft invoices"
    )
    total_paid: str | None = Field(
        None,
        description=(
            "Sum of confirmed allocations applied to active non-draft invoices. "
            "Equals payments.total_received by definition."
        ),
    )
    total_outstanding: str | None = Field(
        None, description="total_invoiced − total_paid (floored at 0 per invoice)"
    )
    by_status: InvoiceStatusCounts


# ---------- Payment aggregates ----------


class UnmatchedIncoming(BaseModel):
    """Incoming payments with zero confirmed allocations, regardless of age.

    Includes payments that have only suggested or rejected allocations.
    Excludes payments with at least one confirmed allocation.

    NOTE: This intentionally differs from the Exceptions API's
    `unmatched_payment`, which applies the age threshold.
    """

    count: int
    amount: str | None = Field(
        None, description="Sum of amount_minor of unmatched incoming payments. null when currency is MIXED."
    )


class PaymentsSummary(BaseModel):
    total_received: str | None = Field(
        None,
        description=(
            "Sum of confirmed allocations applied to active non-draft invoices. "
            "Same definition as invoices.total_paid."
        ),
    )
    incoming_count: int = Field(..., description="All incoming payments (direction='in')")
    outgoing_count: int = Field(..., description="All outgoing payments (direction='out')")
    unmatched_incoming: UnmatchedIncoming


# ---------- Reconciliation aggregates ----------


class ReconciliationSummary(BaseModel):
    pending_suggestions_count: int = Field(
        ..., description="Allocations with status='suggested'"
    )


# ---------- Exception aggregates ----------


class ExceptionTypeCounts(BaseModel):
    missing_document: int = 0
    duplicate_invoice: int = 0
    po_amount_mismatch: int = 0
    overpayment_candidate: int = 0
    ambiguous_payment_match: int = 0
    unmatched_payment: int = 0


class ExceptionSeverityCounts(BaseModel):
    critical: int = 0
    warning: int = 0
    info: int = 0


class ExceptionsSummary(BaseModel):
    total: int = Field(..., description="Total exceptions across all types")
    by_type: ExceptionTypeCounts
    by_severity: ExceptionSeverityCounts


# ---------- Recent activity ----------


class RecentActivityItem(BaseModel):
    id: int
    action: str
    entity_type: str
    entity_id: int | None
    created_at: datetime
    summary: str = Field(
        ...,
        description=(
            "Deterministic human-readable summary derived from action. "
            "Never contains `details_json` content."
        ),
    )


# ---------- Top-level response ----------


class DashboardResponse(BaseModel):
    """Full dashboard response.

    Monetary fields are Decimal strings when the database has a single
    currency; `null` when mixed currencies are detected.
    """

    generated_at: datetime = Field(..., description="Server-side computation timestamp (UTC)")
    currency: str = Field(
        ...,
        description=(
            "Single currency if homogeneous (e.g. 'INR'), or 'MIXED' when "
            "active records span multiple currencies. When 'MIXED', all "
            "monetary fields are null."
        ),
    )
    currency_mix: list[str] | None = Field(
        None,
        description="Distinct currencies present when currency='MIXED'; null otherwise",
    )
    currency_warning: str | None = Field(
        None,
        description="Human-readable warning when currency='MIXED'; null otherwise",
    )
    invoices: InvoicesSummary
    payments: PaymentsSummary
    reconciliation: ReconciliationSummary
    exceptions: ExceptionsSummary
    recent_activity: list[RecentActivityItem]
