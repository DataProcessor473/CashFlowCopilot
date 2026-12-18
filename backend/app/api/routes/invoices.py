"""Invoice API routes."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.common import ListEnvelope, MessageResponse
from app.schemas.invoice import InvoiceCreate, InvoiceResponse, InvoiceUpdate
from app.services import invoice_service

router = APIRouter(prefix="/api/invoices", tags=["invoices"])


@router.post("", response_model=InvoiceResponse, status_code=status.HTTP_201_CREATED)
def create_invoice(payload: InvoiceCreate, db: Session = Depends(get_db)):
    return invoice_service.create_invoice(db, payload)


@router.get("", response_model=ListEnvelope[InvoiceResponse])
def list_invoices(
    status_filter: str | None = Query(default=None, alias="status"),
    customer: str | None = Query(default=None),
    archived: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    items, total = invoice_service.list_invoices(
        db,
        status_filter=status_filter,
        customer=customer,
        archived=archived,
        page=page,
        page_size=page_size,
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/{invoice_id}", response_model=InvoiceResponse)
def get_invoice(invoice_id: int, db: Session = Depends(get_db)):
    return invoice_service.get_invoice(db, invoice_id)


@router.patch("/{invoice_id}", response_model=InvoiceResponse)
def update_invoice(invoice_id: int, payload: InvoiceUpdate, db: Session = Depends(get_db)):
    return invoice_service.update_invoice(db, invoice_id, payload)


@router.post("/{invoice_id}/archive", response_model=InvoiceResponse)
def archive_invoice(invoice_id: int, db: Session = Depends(get_db)):
    return invoice_service.archive_invoice(db, invoice_id)
