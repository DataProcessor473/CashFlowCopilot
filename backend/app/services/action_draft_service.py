"""Action draft lifecycle. Approval records a local decision only; it never sends."""
from __future__ import annotations
from datetime import date, datetime, timezone
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.models.invoice import Invoice
from app.repositories import draft_repo
from app.services import calculation_service, exception_service, audit_service

_ALLOWED_TYPES = {"payment_reminder", "missing_document_request", "other"}
_ALLOWED_STATUSES = {"draft", "approved", "rejected"}


def _exceptions_for_invoice(db: Session, invoice_id: int):
    # Use the existing deterministic missing-document rule directly; unlike a
    # paginated exception list, this cannot omit an invoice beyond page 1.
    return [e for e in exception_service._detect_missing_documents(db) if e.entity_id == invoice_id]


def _validate_invoices(db: Session, *, customer_name: str, invoice_ids: list[int], draft_type: str) -> tuple[str, list[Invoice]]:
    if draft_type not in _ALLOWED_TYPES:
        raise HTTPException(422, f"Invalid draft_type. Allowed: {', '.join(sorted(_ALLOWED_TYPES))}")
    if not invoice_ids:
        raise HTTPException(422, "At least one invoice ID is required.")
    if len(invoice_ids) != len(set(invoice_ids)):
        raise HTTPException(422, "Invoice IDs must be unique.")
    invoices = []
    for invoice_id in invoice_ids:
        inv = db.get(Invoice, invoice_id)
        if inv is None or inv.archived_at is not None or inv.is_draft:
            raise HTTPException(422, f"Invoice ID {invoice_id} is missing, archived, or a draft.")
        if inv.customer_name.strip().casefold() != customer_name.strip().casefold():
            raise HTTPException(422, f"Invoice ID {invoice_id} does not belong to customer '{customer_name}'.")
        if draft_type == "payment_reminder":
            _, outstanding = calculation_service.compute_invoice_totals(db, inv)
            if outstanding <= 0 or inv.due_date is None or inv.due_date >= date.today():
                raise HTTPException(422, f"Invoice ID {invoice_id} is not overdue with an outstanding balance.")
        elif draft_type == "missing_document_request":
            if not any(e.type == "missing_document" for e in _exceptions_for_invoice(db, inv.id)):
                raise HTTPException(422, f"Invoice ID {invoice_id} has no missing-document exception.")
        invoices.append(inv)
    return invoices[0].customer_name, invoices


def create_draft(db: Session, payload) -> object:
    customer, invoices = _validate_invoices(
        db, customer_name=payload.customer_name, invoice_ids=payload.related_invoice_ids,
        draft_type=payload.draft_type,
    )
    draft = draft_repo.create(
        db, customer_name=customer, related_invoice_ids=[i.id for i in invoices],
        draft_type=payload.draft_type, reason=payload.reason, draft_text=payload.draft_text.strip(),
    )
    audit_service.record(db, action="action_draft.created", entity_type="ActionDraft", entity_id=draft.id,
                         details={"draft_type": draft.draft_type, "invoice_count": len(invoices)})
    db.commit(); db.refresh(draft)
    return draft


def get_draft(db: Session, draft_id: int):
    draft = draft_repo.get(db, draft_id)
    if draft is None:
        raise HTTPException(404, "Action draft not found.")
    return draft


def list_drafts(db: Session, *, status: str | None, customer_name: str | None, page: int, page_size: int):
    if status is not None and status not in _ALLOWED_STATUSES:
        raise HTTPException(422, "Invalid status. Allowed: draft, approved, rejected.")
    return draft_repo.list_filtered(db, status=status, customer_name=customer_name, page=page, page_size=page_size)


def update_draft(db: Session, draft_id: int, payload):
    draft = get_draft(db, draft_id)
    if draft.status != "draft":
        raise HTTPException(409, "Only drafts with status 'draft' can be edited.")
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        return draft
    if "draft_text" in changes:
        changes["draft_text"] = changes["draft_text"].strip()
    for key, value in changes.items():
        setattr(draft, key, value)
    audit_service.record(db, action="action_draft.updated", entity_type="ActionDraft", entity_id=draft.id,
                         details={"changed_fields": sorted(changes)})
    db.commit(); db.refresh(draft)
    return draft


def _transition(db: Session, draft_id: int, *, target: str, reviewed_by: str | None):
    draft = get_draft(db, draft_id)
    if draft.status == target:
        return {"draft": draft, "sent": False, "idempotent": True}
    if draft.status != "draft":
        raise HTTPException(409, f"Cannot change a {draft.status} draft to {target}.")
    draft.status = target
    draft.reviewed_at = datetime.now(timezone.utc)
    draft.reviewed_by = reviewed_by.strip() if reviewed_by and reviewed_by.strip() else "user"
    audit_service.record(
        db, action=f"action_draft.{target}", entity_type="ActionDraft", entity_id=draft.id,
        actor=draft.reviewed_by, details={"sent": False},
    )
    db.commit(); db.refresh(draft)
    return {"draft": draft, "sent": False, "idempotent": False}


def approve_draft(db: Session, draft_id: int, *, reviewed_by: str | None = None):
    return _transition(db, draft_id, target="approved", reviewed_by=reviewed_by)


def reject_draft(db: Session, draft_id: int, *, reviewed_by: str | None = None):
    return _transition(db, draft_id, target="rejected", reviewed_by=reviewed_by)
