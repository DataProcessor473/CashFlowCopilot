"""Payment transaction and allocation schemas (Phase 3 uses these)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class PaymentTransactionCreate(BaseModel):
    transaction_reference: str | None = Field(default=None, max_length=128)
    transaction_date: date
    description: str | None = None
    payer_name: str | None = Field(default=None, max_length=255)
    amount: Decimal = Field(..., gt=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    direction: str = Field(default="in", pattern="^(in|out)$")
    source: str = Field(default="manual", pattern="^(manual|csv)$")
    import_batch_id: str | None = Field(default=None, max_length=64)


class PaymentTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    transaction_reference: str | None
    transaction_date: date
    description: str | None
    payer_name: str | None
    amount: str
    currency: str
    direction: str
    source: str
    import_batch_id: str | None
    created_at: datetime
    updated_at: datetime


class PaymentAllocationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    payment_transaction_id: int
    invoice_id: int
    allocated_amount: str
    match_method: str
    match_score: int | None
    status: str
    reviewed_at: datetime | None
    reviewed_by: str | None
    created_at: datetime
    updated_at: datetime
