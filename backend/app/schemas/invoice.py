"""Invoice request/response schemas."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.money import fmt


# ---------- Requests ----------


class InvoiceCreate(BaseModel):
    """POST /api/invoices payload."""

    invoice_number: str = Field(..., min_length=1, max_length=64)
    customer_name: str = Field(..., min_length=1, max_length=255)
    customer_reference: str | None = Field(default=None, max_length=128)

    issue_date: date
    due_date: date

    currency: str = Field(default="INR", min_length=3, max_length=3)
    total_amount: Decimal = Field(..., gt=0, description="Major units, e.g. 100000.00")

    purchase_order_number: str | None = Field(default=None, max_length=64)
    purchase_order_amount: Decimal | None = Field(default=None, gt=0)

    notes: str | None = None
    is_draft: bool = False

    @field_validator("invoice_number", "customer_name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, v: str) -> str:
        return v.upper()

    @field_validator("due_date")
    @classmethod
    def _due_after_issue(cls, v: date, info):
        issue = info.data.get("issue_date")
        if issue and v < issue:
            raise ValueError("due_date must be on or after issue_date")
        return v


class InvoiceUpdate(BaseModel):
    """PATCH /api/invoices/{id} payload. All fields optional."""

    customer_name: str | None = Field(default=None, min_length=1, max_length=255)
    customer_reference: str | None = Field(default=None, max_length=128)
    issue_date: date | None = None
    due_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    total_amount: Decimal | None = Field(default=None, gt=0)
    purchase_order_number: str | None = Field(default=None, max_length=64)
    purchase_order_amount: Decimal | None = Field(default=None, gt=0)
    notes: str | None = None
    is_draft: bool | None = None


# ---------- Responses ----------


class InvoiceResponse(BaseModel):
    """GET /api/invoices/{id} and items in GET /api/invoices."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_number: str
    customer_name: str
    customer_reference: str | None
    issue_date: date
    due_date: date
    currency: str

    total_amount: str = Field(..., description="Decimal string, e.g. '100000.00'")
    paid_amount: str = Field(..., description="Sum of confirmed allocations")
    outstanding_amount: str = Field(..., description="total - paid, floored at 0 for display")
    status: str = Field(..., description="Draft | Unpaid | Partially Paid | Paid | Overdue")

    purchase_order_number: str | None
    purchase_order_amount: str | None

    document_path: str | None
    extraction_status: str
    review_status: str
    source: str

    is_draft: bool
    archived_at: datetime | None
    notes: str | None

    created_at: datetime
    updated_at: datetime
