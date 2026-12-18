"""Customer aggregation route."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.customer import CustomerSummary
from app.services import invoice_service

router = APIRouter(prefix="/api/customers", tags=["customers"])


@router.get("", response_model=list[CustomerSummary])
def list_customers(db: Session = Depends(get_db)):
    """Distinct customers with invoice counts and outstanding totals.

    Customers are derived from invoices (Option A) — no separate Customer
    table exists.
    """
    return invoice_service.customer_summaries(db)
