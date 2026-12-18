"""Shared response envelopes and helpers."""
from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ListEnvelope(BaseModel, Generic[T]):
    """Standard list response: {items, total, page, page_size}."""

    items: list[T]
    total: int = Field(..., description="Total rows matching the filter")
    page: int = Field(..., description="1-based page number")
    page_size: int = Field(..., description="Rows per page")


class MessageResponse(BaseModel):
    """Simple message response, e.g. after archive."""

    detail: str
