"""Dashboard API route — Phase 5.

READ-ONLY aggregation endpoint. Never modifies any records.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.dashboard import DashboardResponse
from app.services import dashboard_service

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get(
    "",
    response_model=DashboardResponse,
    summary="Dashboard metrics (read-only)",
    description=(
        "Aggregate current-state dashboard metrics from the database.\n\n"
        "**Read-only.** No records are modified by this endpoint.\n\n"
        "**Financial definitions:**\n"
        "- `invoices.total_paid` and `payments.total_received` are the **same "
        "metric** — sum of confirmed allocations applied to active, non-draft "
        "invoices. Suggested and rejected allocations never count.\n"
        "- `invoices.total_outstanding` = `total_invoiced − total_paid` "
        "(floored at 0 per invoice).\n"
        "- **Status buckets** (mutually exclusive, precedence): "
        "draft → paid → overdue → partially_paid → unpaid. "
        "An overdue partially-paid invoice appears in `overdue`, not `partially_paid`.\n"
        "- **Draft invoices** are excluded from top-level totals and appear only in "
        "`by_status.draft`. Archived invoices (including archived drafts) are "
        "excluded everywhere.\n"
        "- **`unmatched_incoming`** = incoming payments with **zero confirmed "
        "allocations**, regardless of age. This differs from the Exceptions API's "
        "`unmatched_payment`, which applies the configured age threshold.\n"
        "- **Currency safety:** if active records span multiple currencies, "
        "`currency` is `\"MIXED\"`, `currency_mix` lists the currencies, "
        "`currency_warning` explains it, and all monetary fields are `null`.\n"
        "- **`recent_limit`** is clamped to `[0, 50]`. Negative values return 422."
    ),
)
def get_dashboard(
    recent_limit: int = Query(
        default=10,
        ge=0,
        description=(
            "Number of recent audit events to include. "
            "Values above 50 are silently clamped to 50 by the service. "
            "Negative values return 422."
        ),
    ),
    include_activity: bool = Query(
        default=True,
        description="Include `recent_activity` in the response",
    ),
    db: Session = Depends(get_db),
):
    return dashboard_service.get_dashboard(
        db,
        recent_limit=recent_limit,
        include_activity=include_activity,
    )
