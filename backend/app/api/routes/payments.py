"""Payment API routes.

Endpoints:
    POST /api/payments              create a manual payment
    POST /api/payments/import       import payments from CSV (multipart)
    GET  /api/payments              list payments (filter + pagination)
    GET  /api/payments/{id}         payment detail
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.schemas.common import ListEnvelope
from app.schemas.import_result import ImportResult
from app.schemas.payment import PaymentTransactionCreate, PaymentTransactionResponse
from app.services import payment_service

router = APIRouter(prefix="/api/payments", tags=["payments"])


@router.post("", response_model=PaymentTransactionResponse, status_code=status.HTTP_201_CREATED)
def create_payment(payload: PaymentTransactionCreate, db: Session = Depends(get_db)):
    """Record a payment transaction manually.

    Money is accepted as a Decimal string (e.g. `"40000.00"`) and stored as
    integer minor units (paise). The response returns the amount as a
    Decimal string — never as a floating-point number.

    This endpoint records a **manual** payment. CSV import lives at
    `POST /api/payments/import` and is **not** a live bank connection.
    """
    return payment_service.create_payment(db, payload)


@router.post(
    "/import",
    response_model=ImportResult,
    status_code=status.HTTP_200_OK,
    summary="Import payments from a CSV file",
    description=(
        "Upload a CSV file with the following header (exact order):\n\n"
        "`transaction_date,transaction_reference,description,payer_name,"
        "amount,currency,direction`\n\n"
        "- `transaction_date` must be `YYYY-MM-DD`.\n"
        "- `amount` must be positive.\n"
        "- `currency` is 3 letters (default `INR` if blank).\n"
        "- `direction` is `in` or `out` (default `in` if blank).\n\n"
        "**Row-level validation:** every data row is validated individually. "
        "Accepted rows are committed together; rejected rows are returned "
        "with a reason. Invalid rows are **never silently discarded**.\n\n"
        "**This is a file import, not a live bank connection.**"
    ),
)
async def import_payments_csv(
    file: UploadFile = File(..., description="CSV file following the approved schema"),
    db: Session = Depends(get_db),
):
    # Extension check
    filename = file.filename or ""
    if not filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only .csv files are accepted.",
        )

    # Read with size limit — do NOT trust Content-Length; read in chunks.
    limit = settings.max_csv_size_bytes
    chunks = []
    total = 0
    while True:
        chunk = await file.read(64 * 1024)  # 64 KB chunks
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"CSV file exceeds the {limit}-byte limit.",
            )
        chunks.append(chunk)

    raw = b"".join(chunks)
    return payment_service.import_from_csv(db, raw)


@router.get("", response_model=ListEnvelope[PaymentTransactionResponse])
def list_payments(
    source: str | None = Query(default=None, description="manual or csv"),
    direction: str | None = Query(default=None, description="in or out"),
    payer_name: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """List payments with optional filters and pagination."""
    items, total = payment_service.list_payments(
        db,
        source=source,
        direction=direction,
        payer_name=payer_name,
        page=page,
        page_size=page_size,
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/{payment_id}", response_model=PaymentTransactionResponse)
def get_payment(payment_id: int, db: Session = Depends(get_db)):
    """Get a single payment by id."""
    return payment_service.get_payment(db, payment_id)

