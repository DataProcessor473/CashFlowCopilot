"""Reconciliation API routes (Sub-steps 3.3 + 3.4).

Endpoints:
    POST /api/reconciliation/suggest                    run matcher (3.3)
    GET  /api/reconciliation/suggestions                list current suggestions (3.3)
    POST /api/reconciliation/suggestions/{id}/dismiss   reject a suggestion (3.3, canonical)
    POST /api/reconciliation/confirm/{id}               confirm a suggestion (3.4, changes balances)
    POST /api/reconciliation/allocate                   manual allocate (3.4, changes balances)
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.common import ListEnvelope
from app.schemas.reconciliation import (
    AllocateRequest,
    ConfirmResponse,
    SuggestRequest,
    SuggestResponse,
    SuggestionResponse,
)
from app.services import reconciliation_service

router = APIRouter(prefix="/api/reconciliation", tags=["reconciliation"])


@router.post("/suggest", response_model=SuggestResponse)
def suggest(
    payload: SuggestRequest | None = None,
    db: Session = Depends(get_db),
):
    """Run the deterministic matcher and create *suggested* allocations."""
    payment_id = payload.payment_id if payload else None
    return reconciliation_service.suggest_candidates(db, payment_id)


@router.get("/suggestions", response_model=ListEnvelope[SuggestionResponse])
def list_suggestions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """List all currently-suggested allocations (paginated)."""
    items, total = reconciliation_service.list_suggestions(
        db, page=page, page_size=page_size
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/suggestions/{allocation_id}/dismiss", response_model=SuggestionResponse)
def dismiss_suggestion(allocation_id: int, db: Session = Depends(get_db)):
    """Mark a suggestion as rejected (canonical reject endpoint)."""
    return reconciliation_service.dismiss_suggestion(db, allocation_id)


@router.post("/confirm/{allocation_id}", response_model=ConfirmResponse)
def confirm_suggestion(allocation_id: int, db: Session = Depends(get_db)):
    """Confirm a suggested allocation — **the only path that changes balances**.

    Overpayment, payment-capacity and currency checks run under SQLite's
    write lock. Blocked attempts are audited and do not change any balance.
    """
    return reconciliation_service.confirm_suggestion(db, allocation_id)


@router.post(
    "/allocate",
    response_model=ConfirmResponse,
    status_code=status.HTTP_201_CREATED,
)
def manual_allocate(payload: AllocateRequest, db: Session = Depends(get_db)):
    """Create and confirm a manual allocation in one call."""
    return reconciliation_service.manual_allocate(db, payload)
