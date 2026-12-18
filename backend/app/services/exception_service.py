"""Exception detection service — Phase 3.5.

READ-ONLY: this module never calls db.add, db.commit, db.rollback, or any
mutation method. It only queries and computes. It never writes audit events.

Six deterministic rules are computed from current DB state:
  - missing_document       (active invoice lacking required doc types)
  - duplicate_invoice      (active invoices sharing number + customer)
  - po_amount_mismatch     (purchase_order_amount != total_amount)
  - overpayment_candidate  (confirmed allocations exceed invoice total)
  - ambiguous_payment_match (2+ suggested, 0 confirmed)
  - unmatched_payment      (incoming payment age >= threshold, 0 confirmed)
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.money import from_minor
from app.models.document import Document
from app.models.invoice import Invoice
from app.models.payment_allocation import PaymentAllocation
from app.models.payment_transaction import PaymentTransaction
from app.schemas.exception import ExceptionItem, ExceptionListResponse


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------


def _fmt_minor(minor: int) -> str:
    return str(from_minor(minor))


def _active_invoices(db: Session) -> list[Invoice]:
    """Non-archived invoices. Excludes drafts (not yet expected to have docs)."""
    return (
        db.query(Invoice)
        .filter(Invoice.archived_at.is_(None))
        .filter(Invoice.is_draft.is_(False))
        .order_by(Invoice.id.asc())
        .all()
    )


def _confirmed_sum_for_invoice(db: Session, invoice_id: int) -> int:
    total = (
        db.query(func.coalesce(func.sum(PaymentAllocation.allocated_amount_minor), 0))
        .filter(
            PaymentAllocation.invoice_id == invoice_id,
            PaymentAllocation.status == "confirmed",
        )
        .scalar()
    )
    return int(total or 0)


def _allocation_counts_for_payment(db: Session, payment_id: int) -> tuple[int, int]:
    """Return (suggested_count, confirmed_count) for a payment."""
    rows = (
        db.query(PaymentAllocation.status, func.count(PaymentAllocation.id))
        .filter(PaymentAllocation.payment_transaction_id == payment_id)
        .group_by(PaymentAllocation.status)
        .all()
    )
    counts = {status: int(cnt) for status, cnt in rows}
    return counts.get("suggested", 0), counts.get("confirmed", 0)


# ----------------------------------------------------------------------
# Rule 1 — missing_document
# ----------------------------------------------------------------------


def _detect_missing_documents(db: Session) -> list[ExceptionItem]:
    required_types = settings.required_documents_list
    if not required_types:
        return []

    invoices = _active_invoices(db)
    if not invoices:
        return []

    invoice_ids = [inv.id for inv in invoices]

    # Gather attached document types per invoice (excluding rejected docs)
    doc_rows = (
        db.query(Document.invoice_id, Document.document_type)
        .filter(Document.invoice_id.in_(invoice_ids))
        .filter(Document.verification_status != "rejected")
        .all()
    )
    attached_by_invoice: dict[int, set[str]] = {inv_id: set() for inv_id in invoice_ids}
    for inv_id, doc_type in doc_rows:
        if inv_id is not None and doc_type:
            attached_by_invoice[inv_id].add(doc_type)

    out: list[ExceptionItem] = []
    required_set = set(required_types)

    for inv in invoices:
        attached = attached_by_invoice.get(inv.id, set())
        missing = sorted(required_set - attached)
        if not missing:
            continue

        if len(missing) == 1:
            title = f"Missing {missing[0]} for {inv.invoice_number}"
            detail = (
                f"Required document type '{missing[0]}' is not attached "
                f"to this invoice."
            )
        else:
            title = f"Missing {len(missing)} required documents for {inv.invoice_number}"
            detail = (
                "Required document types "
                + ", ".join(f"'{m}'" for m in missing)
                + " are not attached to this invoice."
            )

        out.append(
            ExceptionItem(
                type="missing_document",
                severity="warning",
                entity_type="Invoice",
                entity_id=inv.id,
                title=title,
                detail=detail,
                suggested_action=(
                    "Upload the missing documents or confirm they are not required."
                ),
                context={
                    "invoice_number": inv.invoice_number,
                    "customer_name": inv.customer_name,
                    "missing_types": missing,
                    "required_types": list(required_types),
                },
            )
        )
    return out


# ----------------------------------------------------------------------
# Rule 2 — duplicate_invoice
# ----------------------------------------------------------------------


def _detect_duplicate_invoices(db: Session) -> list[ExceptionItem]:
    invoices = _active_invoices(db)
    if not invoices:
        return []

    groups: dict[tuple[str, str], list[Invoice]] = {}
    for inv in invoices:
        key = (
            (inv.invoice_number or "").strip().lower(),
            (inv.customer_name or "").strip().lower(),
        )
        groups.setdefault(key, []).append(inv)

    out: list[ExceptionItem] = []
    for (_, _), group in groups.items():
        if len(group) < 2:
            continue
        group_sorted = sorted(group, key=lambda i: i.id)
        primary = group_sorted[0]
        ids = [i.id for i in group_sorted]
        out.append(
            ExceptionItem(
                type="duplicate_invoice",
                severity="warning",
                entity_type="Invoice",
                entity_id=primary.id,
                title=(
                    f"Duplicate invoice candidate: {primary.invoice_number} / "
                    f"{primary.customer_name}"
                ),
                detail=(
                    f"{len(ids)} active invoices share the same number and "
                    f"customer. Review which record is correct."
                ),
                suggested_action=(
                    "Archive the duplicate record, or correct its invoice number."
                ),
                context={
                    "invoice_number": primary.invoice_number,
                    "customer_name": primary.customer_name,
                    "duplicate_ids": ids,
                    "duplicate_count": len(ids),
                },
            )
        )
    return out


# ----------------------------------------------------------------------
# Rule 3 — po_amount_mismatch
# ----------------------------------------------------------------------


def _detect_po_amount_mismatches(db: Session) -> list[ExceptionItem]:
    invoices = _active_invoices(db)
    out: list[ExceptionItem] = []
    for inv in invoices:
        if inv.purchase_order_amount_minor is None:
            continue
        if inv.purchase_order_amount_minor == inv.total_amount_minor:
            continue
        diff = inv.total_amount_minor - inv.purchase_order_amount_minor
        abs_diff = abs(diff)
        sign = "invoice_exceeds_po" if diff > 0 else "invoice_less_than_po"
        out.append(
            ExceptionItem(
                type="po_amount_mismatch",
                severity="warning",
                entity_type="Invoice",
                entity_id=inv.id,
                title=f"Invoice/PO amount mismatch for {inv.invoice_number}",
                detail=(
                    f"Invoice total ({_fmt_minor(inv.total_amount_minor)}) differs "
                    f"from purchase order amount ({_fmt_minor(inv.purchase_order_amount_minor)})."
                ),
                suggested_action=(
                    "Verify the PO and invoice; confirm which amount is correct."
                ),
                context={
                    "invoice_number": inv.invoice_number,
                    "invoice_total": _fmt_minor(inv.total_amount_minor),
                    "purchase_order_number": inv.purchase_order_number,
                    "purchase_order_amount": _fmt_minor(inv.purchase_order_amount_minor),
                    "difference": _fmt_minor(abs_diff),
                    "difference_sign": sign,
                },
            )
        )
    return out


# ----------------------------------------------------------------------
# Rule 4 — overpayment_candidate (severity critical)
# ----------------------------------------------------------------------


def _detect_overpayment_candidates(db: Session) -> list[ExceptionItem]:
    invoices = _active_invoices(db)
    out: list[ExceptionItem] = []
    for inv in invoices:
        confirmed_sum = _confirmed_sum_for_invoice(db, inv.id)
        if confirmed_sum > inv.total_amount_minor:
            excess = confirmed_sum - inv.total_amount_minor
            out.append(
                ExceptionItem(
                    type="overpayment_candidate",
                    severity="critical",
                    entity_type="Invoice",
                    entity_id=inv.id,
                    title=f"Possible overpayment on {inv.invoice_number}",
                    detail=(
                        f"Confirmed allocations ({_fmt_minor(confirmed_sum)}) "
                        f"exceed the invoice total ({_fmt_minor(inv.total_amount_minor)}) "
                        f"by {_fmt_minor(excess)}. Needs review."
                    ),
                    suggested_action=(
                        "Review confirmed allocations; consider reversing an "
                        "allocation or issuing a credit note."
                    ),
                    context={
                        "invoice_number": inv.invoice_number,
                        "invoice_total": _fmt_minor(inv.total_amount_minor),
                        "confirmed_sum": _fmt_minor(confirmed_sum),
                        "excess": _fmt_minor(excess),
                    },
                )
            )
    return out


# ----------------------------------------------------------------------
# Rule 5 — ambiguous_payment_match
# ----------------------------------------------------------------------


def _detect_ambiguous_payment_matches(db: Session) -> list[ExceptionItem]:
    payments = (
        db.query(PaymentTransaction)
        .filter(PaymentTransaction.direction == "in")
        .order_by(PaymentTransaction.id.asc())
        .all()
    )
    out: list[ExceptionItem] = []
    for pay in payments:
        suggested_count, confirmed_count = _allocation_counts_for_payment(db, pay.id)
        if confirmed_count > 0:
            continue
        if suggested_count < 2:
            continue
        suggested_ids = [
            row[0]
            for row in (
                db.query(PaymentAllocation.invoice_id)
                .filter(
                    PaymentAllocation.payment_transaction_id == pay.id,
                    PaymentAllocation.status == "suggested",
                )
                .order_by(PaymentAllocation.invoice_id.asc())
                .all()
            )
        ]
        out.append(
            ExceptionItem(
                type="ambiguous_payment_match",
                severity="warning",
                entity_type="PaymentTransaction",
                entity_id=pay.id,
                title=(
                    f"Multiple suggested matches for payment "
                    f"{pay.transaction_reference or f'#{pay.id}'}"
                ),
                detail=(
                    f"{suggested_count} suggested invoice matches exist; none confirmed. "
                    f"Review to pick the correct invoice."
                ),
                suggested_action=(
                    "Confirm the correct suggestion or dismiss the incorrect ones."
                ),
                context={
                    "transaction_reference": pay.transaction_reference,
                    "payer_name": pay.payer_name,
                    "amount": _fmt_minor(pay.amount_minor),
                    "suggested_count": suggested_count,
                    "suggested_invoice_ids": suggested_ids,
                },
            )
        )
    return out


# ----------------------------------------------------------------------
# Rule 6 — unmatched_payment
# ----------------------------------------------------------------------


def _detect_unmatched_payments(db: Session) -> list[ExceptionItem]:
    threshold_days = settings.unmatched_payment_threshold_days
    if threshold_days <= 0:
        return []

    today = date.today()
    cutoff = today - timedelta(days=threshold_days)

    payments = (
        db.query(PaymentTransaction)
        .filter(PaymentTransaction.direction == "in")
        .filter(PaymentTransaction.transaction_date <= cutoff)
        .order_by(PaymentTransaction.transaction_date.asc(), PaymentTransaction.id.asc())
        .all()
    )

    out: list[ExceptionItem] = []
    for pay in payments:
        _, confirmed_count = _allocation_counts_for_payment(db, pay.id)
        if confirmed_count > 0:
            continue
        age_days = (today - pay.transaction_date).days
        out.append(
            ExceptionItem(
                type="unmatched_payment",
                severity="warning",
                entity_type="PaymentTransaction",
                entity_id=pay.id,
                title=(
                    f"Unmatched payment "
                    f"{pay.transaction_reference or f'#{pay.id}'} ({age_days} days old)"
                ),
                detail=(
                    f"Incoming payment of {_fmt_minor(pay.amount_minor)} "
                    f"from {pay.payer_name or 'unknown payer'} has no confirmed "
                    f"allocation after {age_days} days."
                ),
                suggested_action=(
                    "Investigate whether this payment matches an open invoice, "
                    "or mark it as a non-invoice receipt."
                ),
                context={
                    "transaction_reference": pay.transaction_reference,
                    "payer_name": pay.payer_name,
                    "amount": _fmt_minor(pay.amount_minor),
                    "transaction_date": pay.transaction_date.isoformat(),
                    "age_days": age_days,
                    "threshold_days": threshold_days,
                },
            )
        )
    return out


# ----------------------------------------------------------------------
# Sorting, filtering, pagination
# ----------------------------------------------------------------------


_SEVERITY_RANK = {"critical": 0, "warning": 1, "info": 2}


def _sort_key(item: ExceptionItem) -> tuple[int, str, str, int]:
    return (
        _SEVERITY_RANK.get(item.severity, 99),
        item.type,
        item.entity_type,
        item.entity_id,
    )


def _compute_all(db: Session) -> list[ExceptionItem]:
    items: list[ExceptionItem] = []
    items.extend(_detect_missing_documents(db))
    items.extend(_detect_duplicate_invoices(db))
    items.extend(_detect_po_amount_mismatches(db))
    items.extend(_detect_overpayment_candidates(db))
    items.extend(_detect_ambiguous_payment_matches(db))
    items.extend(_detect_unmatched_payments(db))
    items.sort(key=_sort_key)
    return items


def list_exceptions(
    db: Session,
    *,
    type_filter: str | None,
    severity_filter: str | None,
    entity_type_filter: str | None,
    page: int,
    page_size: int,
) -> ExceptionListResponse:
    """Compute, filter, sort, paginate exceptions. Read-only."""
    items = _compute_all(db)

    if type_filter:
        items = [i for i in items if i.type == type_filter]
    if severity_filter:
        items = [i for i in items if i.severity == severity_filter]
    if entity_type_filter:
        items = [i for i in items if i.entity_type == entity_type_filter]

    total = len(items)
    page = max(page, 1)
    page_size = max(min(page_size, 200), 1)
    start = (page - 1) * page_size
    page_items = items[start : start + page_size]

    return ExceptionListResponse(
        items=page_items,
        total=total,
        page=page,
        page_size=page_size,
        generated_at=datetime.now(timezone.utc),
    )
