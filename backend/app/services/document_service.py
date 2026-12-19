"""Document service — Phase 4.

Business logic for document upload, listing, detail, update, and file retrieval.

FILE SAFETY:
  - UUID filenames; original_filename never used in filesystem paths
  - Atomic write (temp file + os.replace)
  - File cleanup only if commit has NOT yet succeeded
  - Symlink + traversal protection via security.safe_upload_path

AUDIT:
  - document.uploaded (no original_filename, no raw OCR text)
  - document.updated (old→new for every changed field; no audit if unchanged)
"""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import settings
from app.models.document import Document
from app.repositories import document_repo, invoice_repo
from app.schemas.document import (
    DOCUMENT_TYPES,
    VERIFICATION_STATUSES,
    DocumentResponse,
    DocumentUpdate,
)
from app.services import audit_service
from app.utils import ocr


# ----------------------------------------------------------------------
# Serialization
# ----------------------------------------------------------------------


def _parse_extraction(extraction_json: str | None) -> tuple[str, dict | None]:
    """Return (extraction_status, extraction_data_or_None) from extraction_json text."""
    if not extraction_json:
        return "pending", None
    try:
        data = json.loads(extraction_json)
    except Exception:
        return "failed", None
    status_value = data.get("status", "failed") if isinstance(data, dict) else "failed"
    if status_value not in ("pending", "unavailable", "unavailable_pdf", "extracted", "failed"):
        status_value = "failed"
    return status_value, data


def _serialize(doc: Document, *, include_extraction: bool) -> DocumentResponse:
    ext_status, ext_data = _parse_extraction(doc.extraction_json)
    return DocumentResponse(
        id=doc.id,
        invoice_id=doc.invoice_id,
        document_type=doc.document_type,
        original_filename=doc.original_filename,
        file_path=doc.file_path,
        extraction_status=ext_status,
        extraction_data=ext_data if include_extraction else None,
        verification_status=doc.verification_status,
        uploaded_at=doc.uploaded_at,
    )


# ----------------------------------------------------------------------
# File writing helpers
# ----------------------------------------------------------------------


def _read_with_limit(file: UploadFile, limit: int) -> bytes:
    """Read UploadFile in chunks; raise 413 if total exceeds limit."""
    chunks: list[bytes] = []
    total = 0
    chunk_size = 64 * 1024
    while True:
        chunk = file.file.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"File exceeds the {limit}-byte limit.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _write_file_atomically(upload_dir: Path, filename: str, content: bytes) -> Path:
    """Write content to upload_dir/filename atomically. Cleans up temp file on error."""
    upload_dir.mkdir(parents=True, exist_ok=True)
    final_path = upload_dir / filename
    tmp_path = upload_dir / f".tmp-{uuid.uuid4().hex}"
    try:
        with open(tmp_path, "wb") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, final_path)
        return final_path
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


# ----------------------------------------------------------------------
# Upload
# ----------------------------------------------------------------------


def upload_document(
    db: Session,
    *,
    file: UploadFile,
    document_type: str,
    invoice_id: int | None,
    ocr_language: str = "eng",
) -> DocumentResponse:
    """Full upload flow: validate → write file → DB insert → OCR → audit → commit.

    If the commit succeeds, no cleanup runs (even if later code raises).
    If the commit fails or an error occurs before commit, the new file is deleted.
    """
    # --- Validation (no writes yet) ---
    original_filename = file.filename
    extension = security.get_extension(original_filename or "")
    security.validate_extension(extension)

    if document_type not in DOCUMENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid document_type. Allowed: {', '.join(DOCUMENT_TYPES)}",
        )

    if ocr_language not in ocr.SUPPORTED_OCR_LANGUAGES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Invalid ocr_language. Allowed: "
                f"{', '.join(ocr.SUPPORTED_OCR_LANGUAGES)}"
            ),
        )

    if invoice_id is not None:
        if invoice_repo.get(db, invoice_id) is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invoice {invoice_id} not found",
            )

    content = _read_with_limit(file, settings.max_document_size_bytes)

    if len(content) == 0:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="File is empty",
        )

    security.validate_content(content, extension)

    # --- File write (cleanup on failure handled by _write_file_atomically) ---
    safe_name = security.generate_safe_filename(extension)
    final_path = _write_file_atomically(settings.upload_path, safe_name, content)

    # --- DB phase (cleanup only if commit hasn't happened) ---
    committed = False
    try:
        doc = document_repo.create(
            db,
            invoice_id=invoice_id,
            document_type=document_type,
            file_path=safe_name,
            original_filename=security.safe_display_filename(original_filename),
            extraction_json=None,
            verification_status="pending",
        )

        # OCR attempt — never raises.
        # Preserve compatibility with existing two-argument OCR test mocks.
        if ocr_language == settings.tesseract_lang:
            ocr_result = ocr.extract_text(final_path, extension)
        else:
            ocr_result = ocr.extract_text(
                final_path,
                extension,
                language=ocr_language,
            )

        ocr_result.setdefault("language", ocr_language)
        doc.extraction_json = json.dumps(ocr_result)

        # Audit event — no original_filename, no raw OCR text
        audit_service.record(
            db,
            action="document.uploaded",
            entity_type="Document",
            entity_id=doc.id,
            details={
                "document_type": document_type,
                "invoice_id": invoice_id,
                "extraction_status": ocr_result.get("status", "failed"),
            },
        )

        db.commit()
        committed = True
    except Exception:
        db.rollback()
        if not committed and final_path is not None:
            try:
                final_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise

    # --- Post-commit (no cleanup on error) ---
    db.refresh(doc)
    return _serialize(doc, include_extraction=False)


# ----------------------------------------------------------------------
# List / get
# ----------------------------------------------------------------------


def list_documents(
    db: Session,
    *,
    invoice_id: int | None,
    document_type: str | None,
    verification_status: str | None,
    page: int,
    page_size: int,
) -> tuple[list[DocumentResponse], int]:
    if document_type is not None and document_type not in DOCUMENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid document_type. Allowed: {', '.join(DOCUMENT_TYPES)}",
        )
    if verification_status is not None and verification_status not in VERIFICATION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid verification_status. Allowed: {', '.join(VERIFICATION_STATUSES)}",
        )

    items, total = document_repo.list_filtered(
        db,
        invoice_id=invoice_id,
        document_type=document_type,
        verification_status=verification_status,
        page=page,
        page_size=page_size,
    )
    return [_serialize(d, include_extraction=False) for d in items], total


def get_document(db: Session, document_id: int) -> DocumentResponse:
    doc = document_repo.get(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return _serialize(doc, include_extraction=True)


# ----------------------------------------------------------------------
# Update (PATCH)
# ----------------------------------------------------------------------


def update_document(
    db: Session, document_id: int, payload: DocumentUpdate
) -> DocumentResponse:
    """Update document metadata.

    Explicit-null semantics via `model_fields_set`:
      - invoice_id: null         → detach (set invoice_id = None)
      - document_type: null      → 422
      - verification_status: null → 422
      - omitted field            → no change

    Only fields that actually changed are recorded in the audit details,
    with `{field}_old` and `{field}_new` values.
    """
    doc = document_repo.get(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    fields_set = payload.model_fields_set

    # --- Explicit-null validation for non-nullable fields ---
    if "document_type" in fields_set and payload.document_type is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="document_type cannot be null",
        )
    if "verification_status" in fields_set and payload.verification_status is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="verification_status cannot be null",
        )

    # --- Value validation for provided non-null values ---
    if "document_type" in fields_set and payload.document_type is not None:
        if payload.document_type not in DOCUMENT_TYPES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid document_type. Allowed: {', '.join(DOCUMENT_TYPES)}",
            )
    if "verification_status" in fields_set and payload.verification_status is not None:
        if payload.verification_status not in VERIFICATION_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Invalid verification_status. "
                    f"Allowed: {', '.join(VERIFICATION_STATUSES)}"
                ),
            )
    if "invoice_id" in fields_set and payload.invoice_id is not None:
        if invoice_repo.get(db, payload.invoice_id) is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invoice {payload.invoice_id} not found",
            )

    # --- Apply changes + build audit details ---
    changed_fields: list[str] = []
    audit_details: dict = {}

    if "invoice_id" in fields_set:
        new_val = payload.invoice_id  # None means detach
        if doc.invoice_id != new_val:
            changed_fields.append("invoice_id")
            audit_details["invoice_id_old"] = doc.invoice_id
            audit_details["invoice_id_new"] = new_val
            doc.invoice_id = new_val

    if "document_type" in fields_set:
        new_val = payload.document_type  # already validated non-null
        if doc.document_type != new_val:
            changed_fields.append("document_type")
            audit_details["document_type_old"] = doc.document_type
            audit_details["document_type_new"] = new_val
            doc.document_type = new_val

    if "verification_status" in fields_set:
        new_val = payload.verification_status  # already validated non-null
        if doc.verification_status != new_val:
            changed_fields.append("verification_status")
            audit_details["verification_status_old"] = doc.verification_status
            audit_details["verification_status_new"] = new_val
            doc.verification_status = new_val

    if not changed_fields:
        # No-op — no DB write, no audit event
        return _serialize(doc, include_extraction=False)

    audit_details["changed_fields"] = changed_fields
    audit_service.record(
        db,
        action="document.updated",
        entity_type="Document",
        entity_id=doc.id,
        details=audit_details,
    )
    db.commit()
    db.refresh(doc)
    return _serialize(doc, include_extraction=False)


# ----------------------------------------------------------------------
# File retrieval
# ----------------------------------------------------------------------


def get_document_file(db: Session, document_id: int) -> tuple[Path, str, str]:
    """Return (resolved_path, display_filename, media_type).

    Raises 404 if document not found, file missing, or path unsafe.
    """
    doc = document_repo.get(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

    resolved = security.safe_upload_path(settings.upload_path, doc.file_path)

    if not resolved.exists() or not resolved.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

    extension = security.get_extension(doc.file_path)
    media_type = security.media_type_for_extension(extension)
    display_name = doc.original_filename or doc.file_path
    return resolved, display_name, media_type
