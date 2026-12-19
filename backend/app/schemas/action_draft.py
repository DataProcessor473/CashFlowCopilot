"""ActionDraft request and response schemas."""
from __future__ import annotations
import json
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator

DRAFT_TYPES = ("payment_reminder", "missing_document_request", "other")

class ActionDraftCreate(BaseModel):
    customer_name: str = Field(..., min_length=1, max_length=255)
    related_invoice_ids: list[int] = Field(default_factory=list, min_length=1)
    draft_type: str = Field(default="payment_reminder")
    reason: str | None = Field(default=None, max_length=2000)
    draft_text: str = Field(..., min_length=1, max_length=10000)

    @field_validator("customer_name", "draft_text")
    @classmethod
    def strip_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

class ActionDraftPatch(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)
    draft_text: str | None = Field(default=None, min_length=1, max_length=10000)

    @field_validator("draft_text", mode="before")
    @classmethod
    def strip_text(cls, value):
        if value is None:
            raise ValueError("draft_text cannot be null")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("must not be blank")
        return value.strip()

class ActionDraftResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_name: str
    related_invoice_ids: list[int]
    draft_type: str
    reason: str | None
    draft_text: str
    status: str
    reviewed_at: datetime | None
    reviewed_by: str | None
    created_at: datetime
    updated_at: datetime

    @field_validator("related_invoice_ids", mode="before")
    @classmethod
    def decode_ids(cls, value):
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
                return parsed if isinstance(parsed, list) else []
            except (ValueError, TypeError):
                return []
        return value
