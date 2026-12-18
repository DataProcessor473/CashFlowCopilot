"""Invoice business logic."""
from __future__ import annotations

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.money import from_minor, to_minor
from app.models.invoice import Invoice
from app.repositories import invoice_repo
from app.schemas.invoice import InvoiceCreate, InvoiceResponse, InvoiceUpdate
from app.services import audit_service, calculation_service


def _serialize(db: Session, invoice: Invoice) -> InvoiceResponse:
    calc = calculation_service.compute_totals(db, invoice)
    return InvoiceResponse(
        id=invoice.id,
        invoice_number=invoice.invoice_number,
        customer_name=invoice.customer_name,
        customer_reference=invoice.customer_reference,
        issue_date=invoice.issue_date,
        due_date=invoice.due_date,
        currency=invoice.currency,
        total_amount=calc["total"],
        paid_amount=calc["paid"],
        outstanding_amount=calc["outstanding"],
        status=calc["status"],
        purchase_order_number=invoice.purchase_order_number,
        purchase_order_amount=(
            str(from_minor(invoice.purchase_order_amount_minor))
            if invoice.purchase_order_amount_minor is not None
            else None
        ),
        document_path=invoice.document_path,
        extraction_status=invoice.extraction_status,
        review_status=invoice.review_status,
        source=invoice.source,
        is_draft=invoice.is_draft,
        archived_at=invoice.archived_at,
        notes=invoice.notes,
        created_at=invoice.created_at,
        updated_at=invoice.updated_at,
    )


def create_invoice(db: Session, payload: InvoiceCreate) -> InvoiceResponse:
    dup = invoice_repo.find_by_number_and_customer(
        db,
        invoice_number=payload.invoice_number,
        customer_name=payload.customer_name,
    )
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Duplicate invoice candidate: invoice {payload.invoice_number!r} "
                f"already exists for customer {payload.customer_name!r}."
            ),
        )

    fields = {
        "invoice_number": payload.invoice_number,
        "customer_name": payload.customer_name,
        "customer_reference": payload.customer_reference,
        "issue_date": payload.issue_date,
        "due_date": payload.due_date,
        "currency": payload.currency,
        "total_amount_minor": to_minor(payload.total_amount),
        "purchase_order_number": payload.purchase_order_number,
        "purchase_order_amount_minor": (
            to_minor(payload.purchase_order_amount)
            if payload.purchase_order_amount is not None
            else None
        ),
        "notes": payload.notes,
        "is_draft": payload.is_draft,
        "source": "manual",
    }
    invoice = invoice_repo.create(db, **fields)
    audit_service.record(
        db,
        action="invoice.created",
        entity_type="Invoice",
        entity_id=invoice.id,
        details={"invoice_number": invoice.invoice_number, "customer": invoice.customer_name},
    )
    db.commit()
    db.refresh(invoice)
    return _serialize(db, invoice)


def list_invoices(
    db: Session,
    *,
    status_filter: str | None,
    customer: str | None,
    archived: bool,
    page: int,
    page_size: int,
) -> tuple[list[InvoiceResponse], int]:
    items, total = invoice_repo.list_filtered(
        db,
        customer=customer,
        archived=archived,
        page=page,
        page_size=page_size,
    )
    serialized = [_serialize(db, inv) for inv in items]
    if status_filter:
        target = status_filter.strip().lower()
        serialized = [i for i in serialized if i.status.lower() == target]
        total = len(serialized)
    return serialized, total


def get_invoice(db: Session, invoice_id: int) -> InvoiceResponse:
    inv = invoice_repo.get(db, invoice_id)
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return _serialize(db, inv)


def update_invoice(db: Session, invoice_id: int, payload: InvoiceUpdate) -> InvoiceResponse:
    inv = invoice_repo.get(db, invoice_id)
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    if inv.archived_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot update an archived invoice.",
        )

    data = payload.model_dump(exclude_unset=True)
    if "total_amount" in data and data["total_amount"] is not None:
        inv.total_amount_minor = to_minor(data.pop("total_amount"))
    if "purchase_order_amount" in data:
        po = data.pop("purchase_order_amount")
        inv.purchase_order_amount_minor = to_minor(po) if po is not None else None

    for field, value in data.items():
        setattr(inv, field, value)

    audit_service.record(
        db,
        action="invoice.updated",
        entity_type="Invoice",
        entity_id=inv.id,
        details={"fields": list(payload.model_dump(exclude_unset=True).keys())},
    )
    db.commit()
    db.refresh(inv)
    return _serialize(db, inv)


def archive_invoice(db: Session, invoice_id: int) -> InvoiceResponse:
    inv = invoice_repo.get(db, invoice_id)
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    if inv.archived_at is not None:
        return _serialize(db, inv)
    invoice_repo.archive(db, inv)
    audit_service.record(
        db,
        action="invoice.archived",
        entity_type="Invoice",
        entity_id=inv.id,
    )
    db.commit()
    db.refresh(inv)
    return _serialize(db, inv)


def customer_summaries(db: Session) -> list[dict]:
    """Aggregated per-customer view (Option A)."""
    names = invoice_repo.customer_names(db)
    out: list[dict] = []
    for name in names:
        rows = (
            db.query(Invoice)
            .filter(Invoice.customer_name == name, Invoice.archived_at.is_(None))
            .all()
        )
        total_invoiced = 0
        total_outstanding = 0
        for inv in rows:
            calc = calculation_service.compute_totals(db, inv)
            total_invoiced += calc["total_minor"]
            total_outstanding += calc["outstanding_minor"]
        out.append(
            {
                "name": name,
                "invoice_count": len(rows),
                "total_invoiced": str(from_minor(total_invoiced)),
                "total_outstanding": str(from_minor(total_outstanding)),
            }
        )
    return out
