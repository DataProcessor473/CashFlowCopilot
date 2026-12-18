"""Customer aggregation schema (Option A — customers are names on invoices)."""
from __future__ import annotations

from pydantic import BaseModel, Field


class CustomerSummary(BaseModel):
    name: str
    invoice_count: int = Field(..., description="Non-archived invoices for this customer")
    total_invoiced: str = Field(..., description="Sum of total_amount across those invoices")
    total_outstanding: str = Field(..., description="Sum of outstanding across those invoices")
