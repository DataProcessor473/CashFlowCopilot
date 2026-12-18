"""PaymentTransaction repository."""
from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.payment_transaction import PaymentTransaction


def create(db: Session, **fields) -> PaymentTransaction:
    """Insert a PaymentTransaction and flush (id assigned, no commit)."""
    payment = PaymentTransaction(**fields)
    db.add(payment)
    db.flush()
    return payment


def get(db: Session, payment_id: int) -> PaymentTransaction | None:
    return db.get(PaymentTransaction, payment_id)


def find_duplicate(
    db: Session,
    *,
    transaction_reference: str | None,
    transaction_date,
    amount_minor: int,
    payer_name: str | None,
    exclude_id: int | None = None,
) -> PaymentTransaction | None:
    """Duplicate detection for payment records.

    Two payments are considered duplicates if they share:
      - transaction_reference (case-insensitive, trimmed; must be non-empty)
      - transaction_date
      - amount_minor
      - payer_name (case-insensitive, trimmed)

    A payment without a reference cannot be classified as a duplicate
    (there is nothing reliable to match on), so this function returns None
    when transaction_reference is missing/blank.
    """
    if not transaction_reference or not transaction_reference.strip():
        return None

    q = db.query(PaymentTransaction).filter(
        func.lower(PaymentTransaction.transaction_reference) == transaction_reference.strip().lower(),
        PaymentTransaction.transaction_date == transaction_date,
        PaymentTransaction.amount_minor == amount_minor,
    )

    if payer_name:
        q = q.filter(func.lower(PaymentTransaction.payer_name) == payer_name.strip().lower())
    else:
        q = q.filter(PaymentTransaction.payer_name.is_(None))

    if exclude_id is not None:
        q = q.filter(PaymentTransaction.id != exclude_id)

    return q.first()


def list_filtered(
    db: Session,
    *,
    source: str | None = None,
    direction: str | None = None,
    payer_name: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[PaymentTransaction], int]:
    q = db.query(PaymentTransaction)

    if source:
        q = q.filter(func.lower(PaymentTransaction.source) == source.strip().lower())
    if direction:
        q = q.filter(func.lower(PaymentTransaction.direction) == direction.strip().lower())
    if payer_name:
        q = q.filter(func.lower(PaymentTransaction.payer_name) == payer_name.strip().lower())

    q = q.order_by(PaymentTransaction.transaction_date.desc(), PaymentTransaction.id.desc())

    total = q.count()
    page = max(page, 1)
    page_size = max(min(page_size, 200), 1)
    items = q.limit(page_size).offset((page - 1) * page_size).all()
    return items, total
