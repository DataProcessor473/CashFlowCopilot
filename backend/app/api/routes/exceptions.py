"""Exceptions API route — read-only exception reporting (Phase 3.5).

This endpoint is strictly READ-ONLY. It computes exceptions from current
database state without modifying any records, allocations, or audit trails.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.exception import ExceptionListResponse
from app.services import exception_service

router = APIRouter(prefix="/api/exceptions", tags=["exceptions"])

_ALLOWED_TYPES = (
    "missing_document",
    "duplicate_invoice",
    "po_amount_mismatch",
    "overpayment_candidate",
    "ambiguous_payment_match",
    "unmatched_payment",
)
_ALLOWED_SEVERITIES = ("critical", "warning", "info")
_ALLOWED_ENTITY_TYPES = ("Invoice", "PaymentTransaction")


@router.get(
    "",
    response_model=ExceptionListResponse,
    summary="List current exceptions (read-only)",
    description=(
        "Compute and return deterministic exceptions from current database state.\n\n"
        "**Read-only.** This endpoint never modifies invoices, payments, "
        "allocations, or audit trails.\n\n"
        "Exception types:\n"
        "- `missing_document` — active invoice lacking a required document type\n"
        "- `duplicate_invoice` — active invoices sharing number + customer\n"
        "- `po_amount_mismatch` — purchase order amount differs from invoice total\n"
        "- `overpayment_candidate` — confirmed allocations exceed invoice total (critical)\n"
        "- `ambiguous_payment_match` — 2+ suggested matches, 0 confirmed\n"
        "- `unmatched_payment` — incoming payment older than threshold with no confirmed allocation\n\n"
        "Exceptions are computed on the fly; `generated_at` indicates freshness."
    ),
)
def list_exceptions(
    type_filter: str | None = Query(
        default=None,
        alias="type",
        description=f"Filter by exception type. Allowed: {', '.join(_ALLOWED_TYPES)}",
    ),
    severity_filter: str | None = Query(
        default=None,
        alias="severity",
        description=f"Filter by severity. Allowed: {', '.join(_ALLOWED_SEVERITIES)}",
    ),
    entity_type_filter: str | None = Query(
        default=None,
        alias="entity_type",
        description=f"Filter by entity type. Allowed: {', '.join(_ALLOWED_ENTITY_TYPES)}",
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    # Validate filters — return 422 on invalid values (matching FastAPI conventions)
    if type_filter is not None and type_filter not in _ALLOWED_TYPES:
        from fastapi import HTTPException, status as _status

        raise HTTPException(
            status_code=_status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Invalid type '{type_filter}'. "
                f"Allowed: {', '.join(_ALLOWED_TYPES)}"
            ),
        )
    if severity_filter is not None and severity_filter not in _ALLOWED_SEVERITIES:
        from fastapi import HTTPException, status as _status

        raise HTTPException(
            status_code=_status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Invalid severity '{severity_filter}'. "
                f"Allowed: {', '.join(_ALLOWED_SEVERITIES)}"
            ),
        )
    if entity_type_filter is not None and entity_type_filter not in _ALLOWED_ENTITY_TYPES:
        from fastapi import HTTPException, status as _status

        raise HTTPException(
            status_code=_status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Invalid entity_type '{entity_type_filter}'. "
                f"Allowed: {', '.join(_ALLOWED_ENTITY_TYPES)}"
            ),
        )

    return exception_service.list_exceptions(
        db,
        type_filter=type_filter,
        severity_filter=severity_filter,
        entity_type_filter=entity_type_filter,
        page=page,
        page_size=page_size,
    )
