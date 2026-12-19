"""Assistant request and response schemas."""
from __future__ import annotations
from typing import Any
from pydantic import BaseModel, Field, field_validator

class AssistantQueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    customer_name_hint: str | None = Field(default=None, min_length=1, max_length=255)

    @field_validator("question")
    @classmethod
    def question_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("question must not be blank")
        return value

    @field_validator("customer_name_hint")
    @classmethod
    def customer_hint_nonblank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("customer_name_hint must not be blank")
        return value

class AssistantGrounding(BaseModel):
    scope: str
    question_type: str
    invoice_references: list[str]
    unresolved_references: list[str] = Field(default_factory=list)
    ambiguous_references: dict[str, list[int]] = Field(default_factory=dict)
    ambiguous_candidate_customers: dict[str, list[str]] = Field(default_factory=dict)
    resolution_status: str
    invoice_count: int
    exception_count: int

class AssistantQueryResponse(BaseModel):
    answer: str
    grounding: AssistantGrounding
    invoices: list[dict[str, Any]]
    exceptions: list[dict[str, Any]]
    model_used: bool = False
