"""Build query-scoped, verified assistant context from existing database records."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.core.money import fmt

from app.models.invoice import Invoice
from app.services import calculation_service, exception_service

# Invoice references are extracted syntactically, before any database lookup.
_INVOICE_REF_RE = re.compile(r"(?<![A-Z0-9])(?:INV|INVOICE)[-_/]\s*[A-Z0-9][A-Z0-9._/-]{0,31}(?![A-Z0-9])", re.IGNORECASE)


def extract_invoice_references(question: str) -> list[str]:
    refs: list[str] = []
    for match in _INVOICE_REF_RE.finditer(question or ""):
        value = re.sub(r"\s+", "", match.group(0)).upper()
        if value not in refs:
            refs.append(value)
    return refs


@dataclass
class InvoiceResolution:
    resolved: dict[str, int] = field(default_factory=dict)
    ambiguous: dict[str, list[int]] = field(default_factory=dict)
    ambiguous_customer_names: dict[str, list[str]] = field(default_factory=dict)
    unresolved: list[str] = field(default_factory=list)


def resolve_invoice_references(db: Session, references: list[str]) -> InvoiceResolution:
    result = InvoiceResolution()
    for reference in references:
        candidates = (
            db.query(Invoice)
            .filter(
                func.lower(Invoice.invoice_number) == reference.lower(),
                Invoice.archived_at.is_(None),
                Invoice.is_draft.is_(False),
            )
            .order_by(Invoice.id.asc())
            .all()
        )
        if len(candidates) == 1:
            result.resolved[reference] = candidates[0].id
        elif len(candidates) > 1:
            result.ambiguous[reference] = [item.id for item in candidates]
            result.ambiguous_customer_names[reference] = sorted({item.customer_name for item in candidates})
        else:
            result.unresolved.append(reference)
    return result


def detect_question_type(question: str) -> str:
    q = (question or "").lower()
    if re.search(r"\b(po|purchase[ _-]?order)\b", q) and re.search(r"\b(missing|need|request|send|attach|share)\b", q):
        return "missing_document"
    if re.search(r"\b(missing|delivery receipt|goods receipt|grn|document|paperwork)\b", q):
        return "missing_document"
    if re.search(r"\b(unmatched|unallocated|unreconciled)\b", q):
        return "unmatched"
    if re.search(r"\b(exception|issue|problem|mismatch|duplicate|overpayment)\b", q):
        return "exceptions"
    if re.search(r"\b(overdue|late|past due)\b", q):
        return "overdue"
    if re.search(r"\b(outstanding|balance|owed|due amount)\b", q):
        return "outstanding"
    if re.search(r"\b(what should|what can|next step|follow.?up|action required|remind)\b", q):
        return "action_required"
    if re.search(r"\b(status|current position|where do we stand)\b", q):
        return "status_inquiry"
    if re.search(r"\b(paid|payment|invoice|how much|when)\b", q):
        return "invoice_status"
    return "general"


def _all_exceptions(db: Session):
    first = exception_service.list_exceptions(
        db, type_filter=None, severity_filter=None, entity_type_filter=None,
        page=1, page_size=200,
    )
    items = list(first.items)
    pages = (first.total + 199) // 200
    for page in range(2, pages + 1):
        result = exception_service.list_exceptions(
            db, type_filter=None, severity_filter=None, entity_type_filter=None,
            page=page, page_size=200,
        )
        items.extend(result.items)
    return items


def build_context(
    db: Session,
    *,
    question: str,
    customer_name_hint: str | None = None,
) -> dict:
    refs = extract_invoice_references(question)
    resolution = resolve_invoice_references(db, refs)
    invoices: list[Invoice]
    scope = "account"
    customer_name = None

    if refs:
        scope = "invoice"
        ids = list(resolution.resolved.values())
        invoices = db.query(Invoice).filter(Invoice.id.in_(ids)).order_by(Invoice.id).all() if ids else []
    elif customer_name_hint and customer_name_hint.strip():
        scope = "customer"
        customer_name = customer_name_hint.strip()
        invoices = (
            db.query(Invoice)
            .filter(func.lower(Invoice.customer_name) == customer_name.lower(), Invoice.archived_at.is_(None), Invoice.is_draft.is_(False))
            .order_by(Invoice.id).all()
        )
        if invoices:
            customer_name = invoices[0].customer_name
    else:
        active_customers = [row[0] for row in db.query(Invoice.customer_name).filter(
            Invoice.archived_at.is_(None), Invoice.is_draft.is_(False)
        ).distinct().all()]
        mentioned_customers = [name for name in active_customers if name.casefold() in (question or "").casefold()]
        if mentioned_customers:
            scope = "customer"
            invoices = db.query(Invoice).filter(
                func.lower(Invoice.customer_name).in_([name.lower() for name in mentioned_customers]),
                Invoice.archived_at.is_(None), Invoice.is_draft.is_(False),
            ).order_by(Invoice.id).all()
            if len(mentioned_customers) == 1:
                customer_name = mentioned_customers[0]
        else:
            invoices = (
                db.query(Invoice)
                .filter(Invoice.archived_at.is_(None), Invoice.is_draft.is_(False))
                .order_by(Invoice.id).all()
            )

    if customer_name is None and scope == "invoice" and invoices:
        names = {inv.customer_name for inv in invoices}
        customer_name = next(iter(names)) if len(names) == 1 else None

    facts = []
    invoice_ids = []
    for inv in invoices:
        paid, outstanding = calculation_service.compute_invoice_totals(db, inv)
        status = calculation_service.compute_status(inv, paid, outstanding)
        invoice_ids.append(inv.id)
        facts.append({
            "id": inv.id,
            "invoice_number": inv.invoice_number,
            "customer_name": inv.customer_name,
            "currency": inv.currency,
            "total_amount": fmt(inv.total_amount_minor),
            "paid_amount": fmt(paid),
            "outstanding_amount": fmt(outstanding),
            "due_date": inv.due_date.isoformat() if inv.due_date else None,
            "status": status,
        })

    all_exceptions = _all_exceptions(db)
    exceptions = (
        [e for e in all_exceptions if e.entity_type == "Invoice" and e.entity_id in set(invoice_ids)]
        if scope != "account" else all_exceptions
    )
    exception_facts = [
        {"type": e.type, "severity": e.severity, "entity_type": e.entity_type, "entity_id": e.entity_id, "title": e.title, "detail": e.detail}
        for e in exceptions
    ]
    return {
        "scope": scope,
        "customer_name": customer_name,
        "invoice_references": refs,
        "resolution": resolution,
        "invoices": facts,
        "exceptions": exception_facts,
        "question_type": detect_question_type(question),
        "today": date.today().isoformat(),
    }
