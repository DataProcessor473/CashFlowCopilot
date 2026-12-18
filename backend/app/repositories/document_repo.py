"""Document repository — Phase 4."""
from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.document import Document


def create(db: Session, **fields) -> Document:
    doc = Document(**fields)
    db.add(doc)
    db.flush()
    return doc


def get(db: Session, document_id: int) -> Document | None:
    return db.get(Document, document_id)


def list_filtered(
    db: Session,
    *,
    invoice_id: int | None = None,
    document_type: str | None = None,
    verification_status: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[Document], int]:
    q = db.query(Document)
    if invoice_id is not None:
        q = q.filter(Document.invoice_id == invoice_id)
    if document_type:
        q = q.filter(Document.document_type == document_type)
    if verification_status:
        q = q.filter(Document.verification_status == verification_status)

    q = q.order_by(Document.uploaded_at.desc(), Document.id.desc())
    total = q.count()
    page = max(page, 1)
    page_size = max(min(page_size, 200), 1)
    items = q.limit(page_size).offset((page - 1) * page_size).all()
    return items, total
