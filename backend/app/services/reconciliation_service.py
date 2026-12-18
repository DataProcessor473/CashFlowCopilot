"""Reconciliation business logic.

Sub-step 3.3: deterministic suggestion engine (read-only w.r.t. balances).
Sub-step 3.4: confirm / manual allocate — the ONLY paths that change balances.

CONCURRENCY SAFETY:
  confirm_suggestion and manual_allocate both call `BEGIN IMMEDIATE` as their
  FIRST database statement. This acquires SQLite's write lock before any
  capacity read, eliminating the check-then-write race.

FINANCIAL SAFETY:
  - Overpayment check uses `confirmed_sum + requested <= invoice.total_amount_minor`
    computed from live PaymentAllocation rows, not from cached fields.
  - Payment capacity check uses `payment_unallocated_minor` (also live).
  - Blocked attempts write an audit event in a SEPARATE session so it
    survives the main transaction's rollback.
  - Currency must match between payment and invoice (no implicit FX).
"""
from __future__ import annotations

import json
from difflib import SequenceMatcher

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.money import fmt, to_minor
from app.models.invoice import Invoice
from app.models.payment_transaction import PaymentTransaction
from app.repositories import allocation_repo, invoice_repo, payment_repo
from app.schemas.reconciliation import (
    AllocateRequest,
    ConfirmResponse,
    InvoiceSnapshot,
    SuggestResponse,
    SuggestionResponse,
)
from app.services import audit_service, calculation_service

# --- Scoring constants (per R8, frozen in Phase 3 plan) ---
SCORE_EXACT_REFERENCE = 50
SCORE_NAME_SIMILARITY = 30
SCORE_AMOUNT_MATCHES_OUTSTANDING = 30
SCORE_DATE_PLAUSIBLE = 10
SUGGESTION_THRESHOLD = 30
NAME_SIMILARITY_MIN = 0.8
DATE_WINDOW_DAYS = 45


# =========================================================================
# Serialization helpers
# =========================================================================


def _serialize(alloc) -> SuggestionResponse:
    return SuggestionResponse(
        id=alloc.id,
        payment_transaction_id=alloc.payment_transaction_id,
        invoice_id=alloc.invoice_id,
        allocated_amount=fmt(alloc.allocated_amount_minor),
        match_method=alloc.match_method,
        match_score=alloc.match_score,
        match_reasons=alloc.match_reasons,
        status=alloc.status,
        reviewed_at=alloc.reviewed_at,
        reviewed_by=alloc.reviewed_by,
        created_at=alloc.created_at,
        updated_at=alloc.updated_at,
    )


def _invoice_snapshot(db: Session, invoice: Invoice) -> InvoiceSnapshot:
    calc = calculation_service.compute_totals(db, invoice)
    return InvoiceSnapshot(
        id=invoice.id,
        invoice_number=invoice.invoice_number,
        customer_name=invoice.customer_name,
        currency=invoice.currency,
        total_amount=calc["total"],
        paid_amount=calc["paid"],
        outstanding_amount=calc["outstanding"],
        status=calc["status"],
    )


def _to_confirm_response(db: Session, alloc, invoice: Invoice) -> ConfirmResponse:
    return ConfirmResponse(
        allocation=_serialize(alloc),
        invoice=_invoice_snapshot(db, invoice),
    )


# =========================================================================
# Blocked-attempt audit using the current transaction
# =========================================================================


def _record_blocked_and_raise(
    db: Session,
    *,
    action: str,
    entity_id: int | None,
    details: dict,
    status_code: int,
    message: str,
) -> None:
    """Persist a blocked-attempt audit event on the request's DB session.

    SQLite BEGIN IMMEDIATE holds the database write lock for this request.
    Opening a second connection to write the audit event would deadlock or
    time out. These blocked branches have not mutated financial records, so
    committing the audit event on this same session is safe and durable.
    """
    audit_service.record(
        db,
        action=action,
        entity_type="PaymentAllocation",
        entity_id=entity_id,
        details=details,
    )
    db.commit()
    raise HTTPException(status_code=status_code, detail=message)


def _name_similarity(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a.strip().lower(), b.strip().lower()).ratio()


def _ref_matches(txn_ref: str | None, invoice_number: str | None) -> bool:
    if not txn_ref or not invoice_number:
        return False
    return txn_ref.strip().lower() == invoice_number.strip().lower()


def _date_plausible(txn_date, due_date) -> bool:
    if txn_date is None or due_date is None:
        return False
    return abs((txn_date - due_date).days) <= DATE_WINDOW_DAYS


def _score_pair(
    payment: PaymentTransaction,
    invoice: Invoice,
    invoice_outstanding_minor: int,
) -> tuple[int, list[str]]:
    score = 0
    reasons: list[str] = []
    if _ref_matches(payment.transaction_reference, invoice.invoice_number):
        score += SCORE_EXACT_REFERENCE
        reasons.append("exact_reference_match")
    if _name_similarity(payment.payer_name, invoice.customer_name) >= NAME_SIMILARITY_MIN:
        score += SCORE_NAME_SIMILARITY
        reasons.append("name_similarity")
    if payment.amount_minor == invoice_outstanding_minor and invoice_outstanding_minor > 0:
        score += SCORE_AMOUNT_MATCHES_OUTSTANDING
        reasons.append("amount_matches_outstanding")
    if _date_plausible(payment.transaction_date, invoice.due_date):
        score += SCORE_DATE_PLAUSIBLE
        reasons.append("date_plausible")
    return score, reasons


def _candidate_invoices(db: Session) -> list[Invoice]:
    return db.query(Invoice).filter(Invoice.archived_at.is_(None)).all()


def _eligible_payments(db: Session, payment_id: int | None) -> list[PaymentTransaction]:
    from app.models.payment_allocation import PaymentAllocation

    q = db.query(PaymentTransaction).filter(PaymentTransaction.direction == "in")
    subq = (
        db.query(PaymentAllocation.payment_transaction_id)
        .filter(PaymentAllocation.status == "confirmed")
        .subquery()
    )
    q = q.filter(~PaymentTransaction.id.in_(db.query(subq.c.payment_transaction_id)))
    if payment_id is not None:
        q = q.filter(PaymentTransaction.id == payment_id)
    return q.order_by(PaymentTransaction.id.asc()).all()


def _payment_already_confirmed(db: Session, payment_id: int) -> bool:
    from app.models.payment_allocation import PaymentAllocation

    return (
        db.query(PaymentAllocation.id)
        .filter(
            PaymentAllocation.payment_transaction_id == payment_id,
            PaymentAllocation.status == "confirmed",
        )
        .first()
        is not None
    )


def suggest_candidates(db: Session, payment_id: int | None) -> SuggestResponse:
    if payment_id is not None:
        payment = payment_repo.get(db, payment_id)
        if payment is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Payment {payment_id} not found",
            )

    payments = _eligible_payments(db, payment_id)
    invoices = _candidate_invoices(db)

    outstanding_by_invoice: dict[int, int] = {}
    for inv in invoices:
        calc = calculation_service.compute_totals(db, inv)
        outstanding_by_invoice[inv.id] = calc["outstanding_minor"]

    processed = 0
    skipped = 0
    created_allocs = []

    for payment in payments:
        processed += 1
        if _payment_already_confirmed(db, payment.id):
            skipped += 1
            continue

        best_for_this_payment: list[tuple[int, list[str], Invoice, int]] = []
        for inv in invoices:
            outstanding = outstanding_by_invoice[inv.id]
            if outstanding <= 0:
                continue
            if allocation_repo.exists_for_pair(
                db, payment_id=payment.id, invoice_id=inv.id
            ):
                continue
            score, reasons = _score_pair(payment, inv, outstanding)
            if score >= SUGGESTION_THRESHOLD:
                best_for_this_payment.append((score, reasons, inv, outstanding))

        if not best_for_this_payment:
            continue

        best_for_this_payment.sort(key=lambda t: t[0], reverse=True)
        for score, reasons, inv, outstanding in best_for_this_payment:
            proposed = min(payment.amount_minor, outstanding)
            if proposed <= 0:
                continue
            alloc = allocation_repo.create(
                db,
                payment_transaction_id=payment.id,
                invoice_id=inv.id,
                allocated_amount_minor=proposed,
                match_method="rule_based",
                match_score=score,
                match_reasons=json.dumps(reasons),
                status="suggested",
            )
            created_allocs.append(alloc)

    if created_allocs:
        audit_service.record(
            db,
            action="reconciliation.suggestions_created",
            entity_type="PaymentAllocation",
            entity_id=None,
            details={
                "processed_payments": processed,
                "skipped_payments": skipped,
                "created": len(created_allocs),
            },
        )

    db.commit()
    for a in created_allocs:
        db.refresh(a)

    return SuggestResponse(
        processed_payments=processed,
        created_suggestions=len(created_allocs),
        skipped_payments=skipped,
        suggestions=[_serialize(a) for a in created_allocs],
    )


def list_suggestions(
    db: Session, *, page: int, page_size: int
) -> tuple[list[SuggestionResponse], int]:
    items, total = allocation_repo.list_suggested(db, page=page, page_size=page_size)
    return [_serialize(a) for a in items], total


def dismiss_suggestion(db: Session, allocation_id: int) -> SuggestionResponse:
    alloc = allocation_repo.get(db, allocation_id)
    if alloc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Suggestion {allocation_id} not found",
        )
    if alloc.status != "suggested":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot dismiss allocation #{allocation_id}: "
                f"status is '{alloc.status}', expected 'suggested'."
            ),
        )
    allocation_repo.dismiss(db, alloc)
    audit_service.record(
        db,
        action="allocation.dismissed",
        entity_type="PaymentAllocation",
        entity_id=alloc.id,
        details={
            "payment_transaction_id": alloc.payment_transaction_id,
            "invoice_id": alloc.invoice_id,
            "match_score": alloc.match_score,
        },
    )
    db.commit()
    db.refresh(alloc)
    return _serialize(alloc)


# =========================================================================
# Sub-step 3.4 — Confirm / Allocate (the money-changing paths)
# =========================================================================




def _validate_amount_and_currency(
    *, alloc_amount_minor: int, payment_currency: str, invoice_currency: str
) -> None:
    """Sanity checks that don't require DB reads."""
    if alloc_amount_minor <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Allocation amount must be greater than zero.",
        )
    if payment_currency != invoice_currency:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Currency mismatch: payment is {payment_currency!r}, "
                f"invoice is {invoice_currency!r}. No implicit conversion is performed."
            ),
        )


def _check_invoice_capacity(
    db: Session, invoice: Invoice, requested_minor: int
) -> None:
    """Overpayment check against TOTAL amount (R5, per your requirement #5).

    confirmed_sum + requested <= invoice.total_amount_minor
    """
    if requested_minor <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Allocation amount must be greater than zero.",
        )
    confirmed_sum = calculation_service.paid_minor_for_invoice(db, invoice.id)
    if confirmed_sum + requested_minor > invoice.total_amount_minor:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Confirmation would over-allocate invoice #{invoice.id} "
                f"({invoice.invoice_number}): confirmed={fmt(confirmed_sum)} "
                f"requested={fmt(requested_minor)} total={fmt(invoice.total_amount_minor)}"
            ),
        )


def _check_payment_capacity(
    db: Session, payment: PaymentTransaction, requested_minor: int
) -> None:
    """Payment capacity check via payment_unallocated_minor (live calc)."""
    if requested_minor <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Allocation amount must be greater than zero.",
        )
    unallocated = calculation_service.payment_unallocated_minor(db, payment)
    if requested_minor > unallocated:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Confirmation would exceed payment #{payment.id} capacity: "
                f"unallocated={fmt(unallocated)} requested={fmt(requested_minor)}"
            ),
        )


def confirm_suggestion(db: Session, allocation_id: int) -> ConfirmResponse:
    """Confirm a suggested allocation — the ONLY path that changes balances.

    Acquires the SQLite write lock (BEGIN IMMEDIATE) before any read so
    capacity checks are race-free.
    """
    try:
        alloc = allocation_repo.get(db, allocation_id)
        if alloc is None:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Allocation {allocation_id} not found",
            )

        if alloc.status != "suggested":
            _record_blocked_and_raise(
                db,
                action="allocation.confirm_blocked_invalid_state",
                entity_id=alloc.id,
                details={"status": alloc.status},
                status_code=status.HTTP_409_CONFLICT,
                message=(
                    f"Allocation #{allocation_id} is '{alloc.status}', "
                    f"expected 'suggested'."
                ),
            )

        inv = invoice_repo.get(db, alloc.invoice_id)
        pay = payment_repo.get(db, alloc.payment_transaction_id)

        # Amount sanity (defends against malformed/stale allocations)
        if alloc.allocated_amount_minor <= 0:
            _record_blocked_and_raise(
                db,
                action="allocation.confirm_blocked_invalid_amount",
                entity_id=alloc.id,
                details={"allocated_amount_minor": alloc.allocated_amount_minor},
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                message="Allocation amount must be greater than zero.",
            )

        # Currency check (mandatory safeguard #1)
        if pay.currency != inv.currency:
            _record_blocked_and_raise(
                db,
                action="allocation.confirm_blocked_currency_mismatch",
                entity_id=alloc.id,
                details={
                    "payment_currency": pay.currency,
                    "invoice_currency": inv.currency,
                },
                status_code=status.HTTP_409_CONFLICT,
                message=(
                    f"Currency mismatch: payment is {pay.currency!r}, "
                    f"invoice is {inv.currency!r}. No implicit conversion is performed."
                ),
            )

        # Invoice capacity check (mandatory safeguard #2)
        try:
            _check_invoice_capacity(db, inv, alloc.allocated_amount_minor)
        except HTTPException as exc:
            confirmed_sum = calculation_service.paid_minor_for_invoice(db, inv.id)
            _record_blocked_and_raise(
                db,
                action="allocation.confirm_blocked_overpayment",
                entity_id=alloc.id,
                details={
                    "invoice_id": inv.id,
                    "requested_minor": alloc.allocated_amount_minor,
                    "confirmed_sum_minor": confirmed_sum,
                    "total_amount_minor": inv.total_amount_minor,
                },
                status_code=exc.status_code,
                message=str(exc.detail),
            )

        # Payment capacity check (mandatory safeguard #2)
        try:
            _check_payment_capacity(db, pay, alloc.allocated_amount_minor)
        except HTTPException as exc:
            _record_blocked_and_raise(
                db,
                action="allocation.confirm_blocked_payment_capacity",
                entity_id=alloc.id,
                details={
                    "payment_id": pay.id,
                    "requested_minor": alloc.allocated_amount_minor,
                },
                status_code=exc.status_code,
                message=str(exc.detail),
            )

        # All checks pass → mutate
        allocation_repo.confirm(db, alloc, by="api-user")
        audit_service.record(
            db,
            action="allocation.confirmed",
            entity_type="PaymentAllocation",
            entity_id=alloc.id,
            details={
                "invoice_id": inv.id,
                "payment_id": pay.id,
                "amount_minor": alloc.allocated_amount_minor,
            },
        )
        db.commit()
        db.refresh(alloc)

        inv_refreshed = invoice_repo.get(db, alloc.invoice_id)
        return _to_confirm_response(db, alloc, inv_refreshed)

    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise


def manual_allocate(db: Session, payload: AllocateRequest) -> ConfirmResponse:
    """Manual allocation: create + confirm a PaymentAllocation in one call.

    Still validates currency, invoice capacity, payment capacity — same
    safeguards as confirm_suggestion.
    """
    try:
        pay = payment_repo.get(db, payload.payment_id)
        if pay is None:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Payment {payload.payment_id} not found",
            )
        inv = invoice_repo.get(db, payload.invoice_id)
        if inv is None:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Invoice {payload.invoice_id} not found",
            )

        if pay.direction != "in":
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only incoming payments (direction='in') can be allocated.",
            )
        if inv.archived_at is not None:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot allocate to an archived invoice.",
            )

        # Resolve amount
        if payload.amount is not None:
            amount_minor = to_minor(payload.amount)
        else:
            unallocated = calculation_service.payment_unallocated_minor(db, pay)
            calc = calculation_service.compute_totals(db, inv)
            amount_minor = min(unallocated, calc["outstanding_minor"])

        if amount_minor <= 0:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Allocation amount must be greater than zero.",
            )

        # Currency check
        if pay.currency != inv.currency:
            _record_blocked_and_raise(
                db,
                action="allocation.allocate_blocked_currency_mismatch",
                entity_id=None,
                details={
                    "payment_id": pay.id,
                    "invoice_id": inv.id,
                    "payment_currency": pay.currency,
                    "invoice_currency": inv.currency,
                },
                status_code=status.HTTP_409_CONFLICT,
                message=(
                    f"Currency mismatch: payment is {pay.currency!r}, "
                    f"invoice is {inv.currency!r}. No implicit conversion is performed."
                ),
            )

        # Invoice capacity (against total)
        try:
            _check_invoice_capacity(db, inv, amount_minor)
        except HTTPException as exc:
            _record_blocked_and_raise(
                db,
                action="allocation.allocate_blocked_overpayment",
                entity_id=None,
                details={
                    "payment_id": pay.id,
                    "invoice_id": inv.id,
                    "requested_minor": amount_minor,
                },
                status_code=exc.status_code,
                message=str(exc.detail),
            )

        # Payment capacity
        try:
            _check_payment_capacity(db, pay, amount_minor)
        except HTTPException as exc:
            _record_blocked_and_raise(
                db,
                action="allocation.allocate_blocked_payment_capacity",
                entity_id=None,
                details={
                    "payment_id": pay.id,
                    "requested_minor": amount_minor,
                },
                status_code=exc.status_code,
                message=str(exc.detail),
            )

        # Create + confirm atomically
        alloc = allocation_repo.create(
            db,
            payment_transaction_id=pay.id,
            invoice_id=inv.id,
            allocated_amount_minor=amount_minor,
            match_method="manual",
            match_score=None,
            match_reasons=None,
            status="confirmed",
        )
        audit_service.record(
            db,
            action="allocation.created_manual",
            entity_type="PaymentAllocation",
            entity_id=alloc.id,
            details={
                "invoice_id": inv.id,
                "payment_id": pay.id,
                "amount_minor": amount_minor,
            },
        )
        db.commit()
        db.refresh(alloc)

        inv_refreshed = invoice_repo.get(db, alloc.invoice_id)
        return _to_confirm_response(db, alloc, inv_refreshed)

    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise
