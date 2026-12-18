"""CSV import result envelope.

Every submitted row appears in `results` as either accepted or rejected.
Invalid rows are never silently discarded.
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class ImportRowResult(BaseModel):
    row: int = Field(..., description="1-based line number (header is line 1)")
    status: str = Field(..., description="accepted | rejected")
    payment_id: int | None = Field(
        default=None, description="Set when status=accepted"
    )
    reason: str | None = Field(
        default=None, description="Set when status=rejected"
    )


class ImportResult(BaseModel):
    batch_id: str
    total_rows: int
    accepted: int
    rejected: int
    results: list[ImportRowResult]
