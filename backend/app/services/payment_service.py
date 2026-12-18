"""Payment business logic.

Sub-step 3.1: manual create, list, get.
Sub-step 3.2: add CSV import (per-row validation; nothing silently dropped).
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.money import from_minor, to_minor
from app.repositories import payment_repo
from app.schemas.import_result import ImportResult, ImportRowResult
from app.schemas.payment import PaymentTransactionCreate, PaymentTransactionResponse
from app.services import audit_service
from app.utils import csv_parser

# Sanity cap: refuse obviously-future transaction dates (>1 day ahead).
FUTURE_DATE_TOLERANCE_DAYS = 1


def _serialize(payment) -> PaymentTransactionResponse:
    return PaymentTransactionResponse(
        id=payment.id,
        transaction_reference=payment.transaction_reference,
        transaction_date=payment.transaction_date,
        description=payment.description,
        payer_name=payment.payer_name,
        amount=str(from_minor(payment.amount_minor)),
        currency=payment.currency,
        direction=payment.direction,
        source=payment.source,
        import_batch_id=payment.import_batch_id,
        created_at=payment.created_at,
        updated_at=payment.updated_at,
    )


def _validate_transaction_date(txn_date: date) -> None:
    limit = date.today() + timedelta(days=FUTURE_DATE_TOLERANCE_DAYS)
    if txn_date > limit:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"transaction_date cannot be more than "
                f"{FUTURE_DATE_TOLERANCE_DAYS} day(s) in the future."
            ),
        )


def create_payment(db: Session, payload: PaymentTransactionCreate) -> PaymentTransactionResponse:
    _validate_transaction_date(payload.transaction_date)

    amount_minor = to_minor(payload.amount)
    if amount_minor <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="amount must be greater than zero.",
        )

    dup = payment_repo.find_duplicate(
        db,
        transaction_reference=payload.transaction_reference,
        transaction_date=payload.transaction_date,
        amount_minor=amount_minor,
        payer_name=payload.payer_name,
    )
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Duplicate payment: payment #{dup.id} already has the same "
                f"reference, date, amount and payer."
            ),
        )

    payment = payment_repo.create(
        db,
        transaction_reference=payload.transaction_reference,
        transaction_date=payload.transaction_date,
        description=payload.description,
        payer_name=payload.payer_name,
        amount_minor=amount_minor,
        currency=payload.currency,
        direction=payload.direction,
        source="manual",
        import_batch_id=None,
    )
    audit_service.record(
        db,
        action="payment.created",
        entity_type="PaymentTransaction",
        entity_id=payment.id,
        details={
            "amount_minor": amount_minor,
            "direction": payment.direction,
            "source": "manual",
        },
    )
    db.commit()
    db.refresh(payment)
    return _serialize(payment)


def list_payments(
    db: Session,
    *,
    source: str | None,
    direction: str | None,
    payer_name: str | None,
    page: int,
    page_size: int,
) -> tuple[list[PaymentTransactionResponse], int]:
    items, total = payment_repo.list_filtered(
        db,
        source=source,
        direction=direction,
        payer_name=payer_name,
        page=page,
        page_size=page_size,
    )
    return [_serialize(p) for p in items], total


def get_payment(db: Session, payment_id: int) -> PaymentTransactionResponse:
    payment = payment_repo.get(db, payment_id)
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found",
        )
    return _serialize(payment)


# ---------------------------------------------------------------------------
# CSV import (Sub-step 3.2)
# ---------------------------------------------------------------------------


def import_from_csv(db: Session, raw: bytes) -> ImportResult:
    """Import payments from a CSV file.

    Behavior:
      - File-level problems (wrong header, non-UTF-8, empty) -> 422.
      - File size > settings.max_csv_size_bytes -> 413 (checked at route).
      - Every data row is validated individually; nothing is silently dropped.
      - Accepted rows are committed together; rejected rows are reported.
      - All accepted rows share one import_batch_id.
    """
    outcome = csv_parser.parse_csv_bytes(raw)
    if outcome.schema_error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=outcome.schema_error,
        )

    batch_id = uuid.uuid4().hex
    results: list[ImportRowResult] = []
    accepted_count = 0
    rejected_count = 0

    # Track accepted rows so we can commit them together at the end.
    pending_fields: list[dict] = []

    for parsed in outcome.rows:
        row = parsed.data
        errors: list[str] = []

        txn_date, err = csv_parser.parse_date(row["transaction_date"])
        if err:
            errors.append(err)

        amount, err = csv_parser.parse_amount(row["amount"])
        if err:
            errors.append(err)

        currency, err = csv_parser.parse_currency(row["currency"])
        if err:
            errors.append(err)

        direction, err = csv_parser.parse_direction(row["direction"])
        if err:
            errors.append(err)

        txn_date_safe = txn_date
        if txn_date_safe is not None:
            limit = date.today() + timedelta(days=FUTURE_DATE_TOLERANCE_DAYS)
            if txn_date_safe > limit:
                errors.append(
                    f"transaction_date cannot be more than "
                    f"{FUTURE_DATE_TOLERANCE_DAYS} day(s) in the future"
                )

        payer_name = row["payer_name"] or None
        transaction_reference = row["transaction_reference"] or None
        description = row["description"] or None

        if errors:
            rejected_count += 1
            results.append(
                ImportRowResult(
                    row=parsed.row,
                    status="rejected",
                    reason="; ".join(errors),
                )
            )
            continue

        assert amount is not None
        assert currency is not None
        assert direction is not None
        assert txn_date_safe is not None
        amount_minor = to_minor(amount)

        # Duplicate check — against DB (previously imported / manually created)
        dup = payment_repo.find_duplicate(
            db,
            transaction_reference=transaction_reference,
            transaction_date=txn_date_safe,
            amount_minor=amount_minor,
            payer_name=payer_name,
        )
        if dup is not None:
            rejected_count += 1
            results.append(
                ImportRowResult(
                    row=parsed.row,
                    status="rejected",
                    reason=f"duplicate of payment #{dup.id} (same reference, date, amount and payer)",
                )
            )
            continue

        # Duplicate check within the same CSV (same file may have repeated rows)
        already_pending = any(
            (pf["transaction_reference"] or "").strip().lower()
            == (transaction_reference or "").strip().lower()
            and pf["transaction_date"] == txn_date_safe
            and pf["amount_minor"] == amount_minor
            and (pf["payer_name"] or "").strip().lower() == (payer_name or "").strip().lower()
            and transaction_reference  # only matches when a reference exists
            for pf in pending_fields
        )
        if already_pending:
            rejected_count += 1
            results.append(
                ImportRowResult(
                    row=parsed.row,
                    status="rejected",
                    reason="duplicate of an earlier row in the same file",
                )
            )
            continue

        pending_fields.append(
            {
                "transaction_reference": transaction_reference,
                "transaction_date": txn_date_safe,
                "description": description,
                "payer_name": payer_name,
                "amount_minor": amount_minor,
                "currency": currency,
                "direction": direction,
                "source": "csv",
                "import_batch_id": batch_id,
            }
        )
        accepted_count += 1
        results.append(
            ImportRowResult(
                row=parsed.row,
                status="accepted",
                payment_id=None,  # filled after commit
            )
        )

    # Commit accepted rows together (atomic).
    created_payments = []
    if pending_fields:
        try:
            for fields in pending_fields:
                created_payments.append(payment_repo.create(db, **fields))
        except Exception:
            db.rollback()
            raise

    # Fill payment_id into accepted results (they were created in order)
    accepted_results = [r for r in results if r.status == "accepted"]
    for result, payment in zip(accepted_results, created_payments):
        result.payment_id = payment.id

    # Audit event — one per import batch
    audit_service.record(
        db,
        action="payments.csv_imported",
        entity_type="PaymentTransaction",
        entity_id=None,
        details={
            "batch_id": batch_id,
            "total_rows": len(outcome.rows),
            "accepted": accepted_count,
            "rejected": rejected_count,
        },
    )
    db.commit()

    return ImportResult(
        batch_id=batch_id,
        total_rows=len(outcome.rows),
        accepted=accepted_count,
        rejected=rejected_count,
        results=results,
    )
