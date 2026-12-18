"""Invoice repository."""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.invoice import Invoice


def create(db: Session, **fields) -> Invoice:
    inv = Invoice(**fields)
    db.add(inv)
    db.flush()  # assigns id, populates defaults
    return inv


def get(db: Session, invoice_id: int) -> Invoice | None:
    return db.get(Invoice, invoice_id)


def find_by_number_and_customer(
    db: Session, *, invoice_number: str, customer_name: str
) -> Invoice | None:
    """Used for duplicate detection (R4). Case-insensitive, trimmed."""
    return (
        db.query(Invoice)
        .filter(
            func.lower(Invoice.invoice_number) == invoice_number.strip().lower(),
            func.lower(Invoice.customer_name) == customer_name.strip().lower(),
        )
        .first()
    )


def list_filtered(
    db: Session,
    *,
    status: str | None = None,
    customer: str | None = None,
    archived: bool = False,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[Invoice], int]:
    q = db.query(Invoice)
    if archived:
        q = q.filter(Invoice.archived_at.is_not(None))
    else:
        q = q.filter(Invoice.archived_at.is_(None))
    if customer:
        q = q.filter(func.lower(Invoice.customer_name) == customer.strip().lower())

    # status filtering happens in the service layer (needs computation)

    q = q.order_by(Invoice.created_at.desc())
    total = q.count()
    page = max(page, 1)
    page_size = max(min(page_size, 200), 1)
    items = q.limit(page_size).offset((page - 1) * page_size).all()
    return items, total


def customer_names(db: Session) -> list[str]:
    rows = (
        db.query(Invoice.customer_name)
        .filter(Invoice.archived_at.is_(None))
        .distinct()
        .order_by(Invoice.customer_name.asc())
        .all()
    )
    return [r[0] for r in rows]


def archive(db: Session, invoice: Invoice) -> Invoice:
    invoice.archived_at = datetime.now(timezone.utc)
    db.flush()
    return invoice
