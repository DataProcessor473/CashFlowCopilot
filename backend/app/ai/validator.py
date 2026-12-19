"""Validate model-selected template keys against deterministic eligibility rules."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from app.ai.prompts import TEMPLATES

FOLLOWUP_QUESTION_TYPES = {
    "status_inquiry", "action_required", "invoice_status", "overdue",
    "missing_document", "outstanding", "general",
}
NO_ACTION_QUESTION_TYPES = {"status_inquiry", "action_required", "invoice_status"}


def _money_decimal(value: object) -> Decimal:
    try:
        return Decimal(str(value if value is not None else "0"))
    except (TypeError, ValueError, InvalidOperation):
        return Decimal("0")


def eligible_template_keys(facts: dict) -> list[str]:
    exceptions = facts.get("exceptions", [])
    invoices = facts.get("invoices", [])
    qtype = facts.get("question_type", "general")
    keys: list[str] = []
    if exceptions:
        keys.append("review_recommended")

    missing_doc = any(e.get("type") == "missing_document" for e in exceptions)
    overdue_outstanding = False
    today = date.fromisoformat(facts.get("today", date.today().isoformat()))
    for inv in invoices:
        due = inv.get("due_date")
        try:
            due_date = date.fromisoformat(due) if due else None
        except (TypeError, ValueError):
            due_date = None
        outstanding = _money_decimal(inv.get("outstanding_amount", "0"))
        if outstanding > 0 and due_date is not None and due_date < today:
            overdue_outstanding = True
            break

    if (overdue_outstanding or missing_doc) and qtype in FOLLOWUP_QUESTION_TYPES:
        keys.append("customer_followup_option")

    clean_financial_context = bool(invoices) and not exceptions and all(
        _money_decimal(inv.get("outstanding_amount", "0")) == 0 for inv in invoices
    )
    if clean_financial_context and qtype in NO_ACTION_QUESTION_TYPES:
        keys.append("no_action_required")

    return keys


def validate_template_keys(candidate: object, eligible: list[str]) -> list[str]:
    if not isinstance(candidate, list):
        return []
    allowed = set(eligible) & set(TEMPLATES)
    clean: list[str] = []
    for key in candidate:
        if isinstance(key, str) and key in allowed and key not in clean:
            clean.append(key)
        if len(clean) == 2:
            break
    return clean
