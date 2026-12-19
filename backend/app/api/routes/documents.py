"""Documents API routes — Phase 4.

Endpoints:
    POST   /api/documents              upload a document (multipart)
    GET    /api/documents              list documents (filters + pagination)
    GET    /api/documents/{id}         document detail (extraction_data populated)
    PATCH  /api/documents/{id}         update metadata / attach invoice / verify-reject
    GET    /api/documents/{id}/file    download file (inline)

No DELETE endpoint — set verification_status='rejected' for unwanted documents.

Note: The FastAPI/Pydantic combination on this project (FastAPI 0.168.3 +
Pydantic 2.14) has a ForwardRef resolution issue when `File(...)` carries a
`description=...`. To avoid the PydanticUserError at request time, we omit
the `description` argument on File/Form declarations.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.common import ListEnvelope
from app.schemas.document import (
    DOCUMENT_TYPES,
    VERIFICATION_STATUSES,
    DocumentResponse,
    DocumentUpdate,
)
from app.services import document_service

router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a document",
    description=(
        "Upload a PDF, PNG, JPG, or JPEG document. Extension and magic bytes are "
        "validated; the file content must match the extension. Maximum size is "
        "configured (default 10 MB).\n\n"
        "OCR is attempted for images when Tesseract is available. PDFs are stored "
        "as `extraction_status='unavailable_pdf'` — verify manually.\n\n"
        "**Uploaded documents are unverified until a human PATCHes "
        "`verification_status` to `verified`. Pending documents count as present "
        "for the missing-document exception check** (existing Phase 3.5 behavior)."
    ),
)
async def upload_document(
    file: UploadFile = File(...),
    document_type: str = Form(...),
    invoice_id: int | None = Form(default=None),
    ocr_language: str = Form(default="eng"),
    db: Session = Depends(get_db),
):
    return document_service.upload_document(
        db,
        file=file,
        document_type=document_type,
        invoice_id=invoice_id,
        ocr_language=ocr_language,
    )

@router.get("", response_model=ListEnvelope[DocumentResponse])
def list_documents(
    invoice_id: int | None = Query(default=None),
    document_type: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """List documents with optional filters. `extraction_data` is always null in list responses."""
    items, total = document_service.list_documents(
        db,
        invoice_id=invoice_id,
        document_type=document_type,
        verification_status=verification_status,
        page=page,
        page_size=page_size,
    )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(document_id: int, db: Session = Depends(get_db)):
    """Get document detail — includes parsed `extraction_data`."""
    return document_service.get_document(db, document_id)


@router.patch("/{document_id}", response_model=DocumentResponse)
def update_document(
    document_id: int,
    payload: DocumentUpdate,
    db: Session = Depends(get_db),
):
    """Update document metadata."""
    return document_service.update_document(db, document_id, payload)


@router.get("/{document_id}/file")
def get_document_file(document_id: int, db: Session = Depends(get_db)):
    """Download the stored file with Content-Disposition: inline."""
    resolved_path, display_name, media_type = document_service.get_document_file(
        db, document_id
    )
    safe_name = "".join(c for c in display_name if c not in '"\r\n')
    return FileResponse(
        path=str(resolved_path),
        media_type=media_type,
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}"',
        },
    )
