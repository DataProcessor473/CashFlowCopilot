"""Deterministic financial calculations (rules.md §3).

Status computation (R1):
  Draft          : invoice.is_draft is True
  Paid           : outstanding == 0
  Partially Paid : 0 < paid < total
  Unpaid         : paid == 0 and not yet past due
  Overdue        : outstanding > 0 and due_date < today
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.money import from_minor
from app.models.invoice import Invoice
from app.models.payment_allocation import PaymentAllocation
from app.models.payment_transaction import PaymentTransaction


def paid_minor_for_invoice(db: Session, invoice_id: int) -> int:
    """Sum of confirmed allocations only (rules.md §3.3)."""
    total = (
        db.query(func.coalesce(func.sum(PaymentAllocation.allocated_amount_minor), 0))
        .filter(
            PaymentAllocation.invoice_id == invoice_id,
            PaymentAllocation.status == "confirmed",
        )
        .scalar()
    )
    return int(total or 0)


def payment_unallocated_minor(db: Session, payment: PaymentTransaction) -> int:
    """Payment amount minus the sum of its CONFIRMED allocations.

    Only confirmed allocations reduce a payment's available amount
    (rules.md §3.3 — 'suggested' and 'rejected' do not).
    Returns integer paise; floored at 0 for safety.
    """
    confirmed = (
        db.query(func.coalesce(func.sum(PaymentAllocation.allocated_amount_minor), 0))
        .filter(
            PaymentAllocation.payment_transaction_id == payment.id,
            PaymentAllocation.status == "confirmed",
        )
        .scalar()
    )
    remaining = payment.amount_minor - int(confirmed or 0)
    return max(remaining, 0)


def compute_invoice_totals(db: Session, invoice: Invoice) -> tuple[int, int]:
    """Return (paid_minor, outstanding_minor) for an invoice."""
    paid = paid_minor_for_invoice(db, invoice.id)
    outstanding = max(invoice.total_amount_minor - paid, 0)
    return paid, outstanding


def compute_status(
    invoice: Invoice,
    paid_minor: int,
    outstanding_minor: int,
    today: date | None = None,
) -> str:
    if invoice.is_draft:
        return "Draft"
    if outstanding_minor == 0:
        return "Paid"
    if paid_minor > 0:
        if invoice.due_date < (today or date.today()):
            return "Overdue"
        return "Partially Paid"
    if invoice.due_date < (today or date.today()):
        return "Overdue"
    return "Unpaid"


def compute_totals(db: Session, invoice: Invoice) -> dict:
    """Convenience bundle used by the API layer."""
    paid_minor, outstanding_minor = compute_invoice_totals(db, invoice)
    return {
        "paid_minor": paid_minor,
        "outstanding_minor": outstanding_minor,
        "total_minor": invoice.total_amount_minor,
        "paid": str(from_minor(paid_minor)),
        "outstanding": str(from_minor(outstanding_minor)),
        "total": str(from_minor(invoice.total_amount_minor)),
        "status": compute_status(invoice, paid_minor, outstanding_minor),
    }
