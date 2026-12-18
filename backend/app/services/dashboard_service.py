"""Dashboard aggregation service — Phase 5.

READ-ONLY: no db.add, no db.commit, no db.rollback, no audit writes.
Reuses calculation_service and exception_service for consistency.

DEFINITIONS (final, per user corrections):
  - Active finalized invoices: archived_at IS NULL AND is_draft = false
  - Active draft invoices:     archived_at IS NULL AND is_draft = true
  - Archived drafts:           archived_at IS NOT NULL (excluded everywhere)
  - total_paid = total_received = SUM(confirmed allocations) for ACTIVE NON-DRAFT invoices
  - unmatched_incoming = incoming payments with ZERO confirmed allocations (any age)
  - pending_suggestions_count = ALL allocations with status='suggested'
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.money import fmt
from app.models.audit_event import AuditEvent
from app.models.document import Document
from app.models.invoice import Invoice
from app.models.payment_allocation import PaymentAllocation
from app.models.payment_transaction import PaymentTransaction
from app.schemas.dashboard import (
    DashboardResponse,
    ExceptionSeverityCounts,
    ExceptionsSummary,
    ExceptionTypeCounts,
    InvoicesSummary,
    InvoiceStatusCounts,
    PaymentsSummary,
    RecentActivityItem,
    ReconciliationSummary,
    StatusBucket,
    UnmatchedIncoming,
)
from app.services import calculation_service, exception_service


RECENT_LIMIT_DEFAULT = 10
RECENT_LIMIT_MAX = 50


# ----------------------------------------------------------------------
# Invoice collections
# ----------------------------------------------------------------------


def _active_finalized_invoices(db: Session) -> list[Invoice]:
    """archived_at IS NULL AND is_draft = false"""
    return (
        db.query(Invoice)
        .filter(Invoice.archived_at.is_(None))
        .filter(Invoice.is_draft.is_(False))
        .order_by(Invoice.id.asc())
        .all()
    )


def _active_draft_invoices(db: Session) -> list[Invoice]:
    """archived_at IS NULL AND is_draft = true"""
    return (
        db.query(Invoice)
        .filter(Invoice.archived_at.is_(None))
        .filter(Invoice.is_draft.is_(True))
        .order_by(Invoice.id.asc())
        .all()
    )


def _all_active_invoices(db: Session) -> list[Invoice]:
    """archived_at IS NULL — both draft and finalized. Used for currency detection."""
    return (
        db.query(Invoice)
        .filter(Invoice.archived_at.is_(None))
        .all()
    )


# ----------------------------------------------------------------------
# Currency detection
# ----------------------------------------------------------------------


def _detect_currencies(db: Session) -> list[str]:
    """Distinct currencies across active invoices and all payment transactions.

    Payments of any direction are included because they can be allocated to
    invoices; if a payment in USD is later allocated to an INR invoice, the
    confirm-time guard blocks it — but we should still surface that mixed
    currencies exist.
    """
    inv_currencies = {
        row[0]
        for row in db.query(Invoice.currency)
        .filter(Invoice.archived_at.is_(None))
        .distinct()
        .all()
    }
    pay_currencies = {
        row[0]
        for row in db.query(PaymentTransaction.currency).distinct().all()
    }
    combined = inv_currencies | pay_currencies
    return sorted(c for c in combined if c)


# ----------------------------------------------------------------------
# Status bucket computation
# ----------------------------------------------------------------------


def _bucket_for_invoice(
    db: Session, inv: Invoice, today: date
) -> tuple[str, int, int]:
    """Return (bucket, total_minor, outstanding_minor) for an invoice.

    Uses calculation_service.compute_totals for paid/outstanding.

    Buckets (mutually exclusive, per precedence):
      - "paid"           : outstanding == 0
      - "overdue"        : outstanding > 0 AND due_date < today
      - "partially_paid" : 0 < paid < total AND NOT overdue
      - "unpaid"         : paid == 0 AND NOT overdue
    """
    calc = calculation_service.compute_totals(db, inv)
    paid_minor = calc["paid_minor"]
    outstanding_minor = calc["outstanding_minor"]
    total_minor = inv.total_amount_minor

    if outstanding_minor == 0:
        return "paid", total_minor, outstanding_minor

    is_overdue = inv.due_date < today

    if is_overdue:
        return "overdue", total_minor, outstanding_minor

    if paid_minor > 0:
        return "partially_paid", total_minor, outstanding_minor

    return "unpaid", total_minor, outstanding_minor


# ----------------------------------------------------------------------
# Invoices aggregation
# ----------------------------------------------------------------------


def _aggregate_invoices(
    db: Session, finalized: list[Invoice], drafts: list[Invoice], currency_ok: bool
) -> InvoicesSummary:
    today = date.today()

    counts = {
        "paid": {"count": 0, "amount_minor": 0},
        "partially_paid": {"count": 0, "amount_minor": 0},
        "unpaid": {"count": 0, "amount_minor": 0},
        "overdue": {"count": 0, "amount_minor": 0},
        "draft": {"count": 0, "amount_minor": 0},
    }

    total_invoiced = 0
    total_paid = 0
    total_outstanding = 0

    for inv in finalized:
        bucket, total_minor, outstanding_minor = _bucket_for_invoice(db, inv, today)
        paid_minor = total_minor - outstanding_minor  # ≡ confirmed sum for this invoice

        total_invoiced += total_minor
        total_paid += paid_minor
        total_outstanding += outstanding_minor

        counts[bucket]["count"] += 1
        # Amount semantics differ per bucket (documented in schema):
        if bucket == "paid":
            counts[bucket]["amount_minor"] += total_minor
        elif bucket in ("partially_paid", "overdue"):
            counts[bucket]["amount_minor"] += outstanding_minor
        elif bucket == "unpaid":
            counts[bucket]["amount_minor"] += total_minor

    # Drafts: separate bucket, not in top-level totals
    draft_total = 0
    for inv in drafts:
        counts["draft"]["count"] += 1
        counts["draft"]["amount_minor"] += inv.total_amount_minor
        draft_total += inv.total_amount_minor

    def _amt(minor: int) -> str | None:
        return fmt(minor) if currency_ok else None

    return InvoicesSummary(
        total_count=len(finalized),
        total_invoiced=_amt(total_invoiced),
        total_paid=_amt(total_paid),
        total_outstanding=_amt(total_outstanding),
        by_status=InvoiceStatusCounts(
            paid=StatusBucket(count=counts["paid"]["count"], amount=_amt(counts["paid"]["amount_minor"])),
            partially_paid=StatusBucket(
                count=counts["partially_paid"]["count"],
                amount=_amt(counts["partially_paid"]["amount_minor"]),
            ),
            unpaid=StatusBucket(count=counts["unpaid"]["count"], amount=_amt(counts["unpaid"]["amount_minor"])),
            overdue=StatusBucket(count=counts["overdue"]["count"], amount=_amt(counts["overdue"]["amount_minor"])),
            draft=StatusBucket(count=counts["draft"]["count"], amount=_amt(counts["draft"]["amount_minor"])),
        ),
    )


# ----------------------------------------------------------------------
# Payments aggregation
# ----------------------------------------------------------------------


def _confirmed_allocations_for_invoice_ids(
    db: Session, invoice_ids: list[int]
) -> int:
    """Sum of confirmed allocations across the given invoice ids."""
    if not invoice_ids:
        return 0
    total = (
        db.query(func.coalesce(func.sum(PaymentAllocation.allocated_amount_minor), 0))
        .filter(PaymentAllocation.invoice_id.in_(invoice_ids))
        .filter(PaymentAllocation.status == "confirmed")
        .scalar()
    )
    return int(total or 0)


def _aggregate_payments(
    db: Session,
    finalized_invoice_ids: list[int],
    currency_ok: bool,
) -> PaymentsSummary:
    incoming_count = (
        db.query(func.count(PaymentTransaction.id))
        .filter(PaymentTransaction.direction == "in")
        .scalar()
    )
    outgoing_count = (
        db.query(func.count(PaymentTransaction.id))
        .filter(PaymentTransaction.direction == "out")
        .scalar()
    )

    # total_received = confirmed allocations for active non-draft invoices
    total_received_minor = _confirmed_allocations_for_invoice_ids(
        db, finalized_invoice_ids
    )

    # unmatched incoming = payments with ZERO confirmed allocations (any age)
    incoming = (
        db.query(PaymentTransaction)
        .filter(PaymentTransaction.direction == "in")
        .all()
    )

    confirmed_payment_ids = {
        row[0]
        for row in db.query(PaymentAllocation.payment_transaction_id)
        .filter(PaymentAllocation.status == "confirmed")
        .distinct()
        .all()
    }

    unmatched_count = 0
    unmatched_amount_minor = 0
    for pay in incoming:
        if pay.id not in confirmed_payment_ids:
            unmatched_count += 1
            unmatched_amount_minor += pay.amount_minor

    def _amt(minor: int) -> str | None:
        return fmt(minor) if currency_ok else None

    return PaymentsSummary(
        total_received=_amt(total_received_minor),
        incoming_count=int(incoming_count or 0),
        outgoing_count=int(outgoing_count or 0),
        unmatched_incoming=UnmatchedIncoming(
            count=unmatched_count,
            amount=_amt(unmatched_amount_minor),
        ),
    )


# ----------------------------------------------------------------------
# Reconciliation
# ----------------------------------------------------------------------


def _aggregate_reconciliation(db: Session) -> ReconciliationSummary:
    count = (
        db.query(func.count(PaymentAllocation.id))
        .filter(PaymentAllocation.status == "suggested")
        .scalar()
    )
    return ReconciliationSummary(pending_suggestions_count=int(count or 0))


# ----------------------------------------------------------------------
# Exceptions
# ----------------------------------------------------------------------


def _aggregate_exceptions(db: Session) -> ExceptionsSummary:
    # Reuse exception_service (read-only). Do not call list_exceptions — it
    # returns a paginated view. Use the internal aggregator.
    items = exception_service._compute_all(db)

    by_type = {
        "missing_document": 0,
        "duplicate_invoice": 0,
        "po_amount_mismatch": 0,
        "overpayment_candidate": 0,
        "ambiguous_payment_match": 0,
        "unmatched_payment": 0,
    }
    by_severity = {"critical": 0, "warning": 0, "info": 0}

    for item in items:
        if item.type in by_type:
            by_type[item.type] += 1
        if item.severity in by_severity:
            by_severity[item.severity] += 1

    return ExceptionsSummary(
        total=len(items),
        by_type=ExceptionTypeCounts(**by_type),
        by_severity=ExceptionSeverityCounts(**by_severity),
    )


# ----------------------------------------------------------------------
# Recent activity
# ----------------------------------------------------------------------


_ACTION_SUMMARY = {
    "invoice.created": "Invoice created",
    "invoice.updated": "Invoice updated",
    "invoice.archived": "Invoice archived",
    "payment.created": "Payment recorded",
    "payments.csv_imported": "CSV payments imported",
    "reconciliation.suggestions_created": "Reconciliation suggestions generated",
    "allocation.confirmed": "Allocation confirmed",
    "allocation.created_manual": "Manual allocation created",
    "allocation.dismissed": "Suggestion dismissed",
    "allocation.confirm_blocked_invalid_state": "Blocked confirm attempt — allocation in wrong state",
    "allocation.confirm_blocked_invalid_amount": "Blocked confirm attempt — invalid amount",
    "allocation.confirm_blocked_currency_mismatch": "Blocked confirm attempt — currency mismatch",
    "allocation.confirm_blocked_overpayment": "Blocked confirm attempt — overpayment",
    "allocation.confirm_blocked_payment_capacity": "Blocked confirm attempt — payment capacity exceeded",
    "allocation.allocate_blocked_currency_mismatch": "Blocked manual allocation — currency mismatch",
    "allocation.allocate_blocked_overpayment": "Blocked manual allocation — overpayment",
    "allocation.allocate_blocked_payment_capacity": "Blocked manual allocation — payment capacity exceeded",
}


def _summary_for_action(action: str) -> str:
    if action in _ACTION_SUMMARY:
        return _ACTION_SUMMARY[action]
    # Fallback: deterministic humanization
    return action.replace(".", " — ").replace("_", " ").strip().capitalize()


def _aggregate_recent_activity(
    db: Session, limit: int
) -> list[RecentActivityItem]:
    if limit <= 0:
        return []
    rows = (
        db.query(AuditEvent)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(limit)
        .all()
    )
    return [
        RecentActivityItem(
            id=r.id,
            action=r.action,
            entity_type=r.entity_type,
            entity_id=r.entity_id,
            created_at=r.created_at,
            summary=_summary_for_action(r.action),
        )
        for r in rows
    ]


# ----------------------------------------------------------------------
# Public entry point
# ----------------------------------------------------------------------


def get_dashboard(
    db: Session,
    *,
    recent_limit: int = RECENT_LIMIT_DEFAULT,
    include_activity: bool = True,
) -> DashboardResponse:
    """Compute the full dashboard. Read-only."""
    # Clamp limit
    limit = max(0, min(int(recent_limit), RECENT_LIMIT_MAX))

    finalized = _active_finalized_invoices(db)
    drafts = _active_draft_invoices(db)
    currencies = _detect_currencies(db)

    currency_ok = len(currencies) <= 1
    if currency_ok:
        currency_value = currencies[0] if currencies else "INR"
    else:
        currency_value = "MIXED"
    currency_mix = None if currency_ok else currencies
    currency_warning = (
        None
        if currency_ok
        else (
            f"Active records span multiple currencies ({', '.join(currencies)}). "
            f"Dashboard monetary aggregates require a single currency. "
            f"Monetary fields are null; counts remain valid."
        )
    )

    invoices_summary = _aggregate_invoices(db, finalized, drafts, currency_ok)
    finalized_ids = [inv.id for inv in finalized]
    payments_summary = _aggregate_payments(db, finalized_ids, currency_ok)
    reconciliation_summary = _aggregate_reconciliation(db)
    exceptions_summary = _aggregate_exceptions(db)

    activity = _aggregate_recent_activity(db, limit) if include_activity else []

    return DashboardResponse(
        generated_at=datetime.now(timezone.utc),
        currency=currency_value,
        currency_mix=currency_mix,
        currency_warning=currency_warning,
        invoices=invoices_summary,
        payments=payments_summary,
        reconciliation=reconciliation_summary,
        exceptions=exceptions_summary,
        recent_activity=activity,
    )
