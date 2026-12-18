"""PaymentAllocation repository.

Sub-step 3.3 (suggestions):
  - create          : insert a suggestion
  - get             : fetch by id
  - exists_for_pair : prevent duplicate suggestions for (payment, invoice)
  - list_suggested  : list all status='suggested' allocations (paginated)
  - dismiss         : flip status='suggested' -> 'rejected'

Sub-step 3.4 (confirmation):
  - confirm         : flip status='suggested' -> 'confirmed' with review metadata
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.payment_allocation import PaymentAllocation


def create(db: Session, **fields) -> PaymentAllocation:
    alloc = PaymentAllocation(**fields)
    db.add(alloc)
    db.flush()
    return alloc


def get(db: Session, allocation_id: int) -> PaymentAllocation | None:
    return db.get(PaymentAllocation, allocation_id)


def exists_for_pair(
    db: Session,
    *,
    payment_id: int,
    invoice_id: int,
    statuses: tuple[str, ...] = ("suggested", "confirmed"),
) -> bool:
    return (
        db.query(PaymentAllocation.id)
        .filter(
            PaymentAllocation.payment_transaction_id == payment_id,
            PaymentAllocation.invoice_id == invoice_id,
            PaymentAllocation.status.in_(statuses),
        )
        .first()
        is not None
    )


def list_suggested(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[PaymentAllocation], int]:
    q = (
        db.query(PaymentAllocation)
        .filter(PaymentAllocation.status == "suggested")
        .order_by(PaymentAllocation.id.asc())
    )
    total = q.count()
    page = max(page, 1)
    page_size = max(min(page_size, 200), 1)
    items = q.limit(page_size).offset((page - 1) * page_size).all()
    return items, total


def dismiss(db: Session, alloc: PaymentAllocation, *, by: str = "api-user") -> PaymentAllocation:
    """Mark a suggestion as rejected. Caller commits."""
    alloc.status = "rejected"
    alloc.reviewed_at = datetime.now(timezone.utc)
    alloc.reviewed_by = by
    db.flush()
    return alloc


def confirm(db: Session, alloc: PaymentAllocation, *, by: str = "api-user") -> PaymentAllocation:
    """Mark a suggestion as confirmed. Caller commits."""
    alloc.status = "confirmed"
    alloc.reviewed_at = datetime.now(timezone.utc)
    alloc.reviewed_by = by
    db.flush()
    return alloc
