"""Deterministic assistant answers with optional bounded local template selection."""
from __future__ import annotations
from sqlalchemy.orm import Session
from app.ai.context_builder import build_context
from app.ai.ollama_client import select_template_keys
from app.ai.prompts import TEMPLATES
from app.ai.validator import eligible_template_keys, validate_template_keys


def _resolution_status(resolution) -> str:
    if resolution.ambiguous:
        return "ambiguous"
    if resolution.unresolved and resolution.resolved:
        return "partially_resolved"
    if resolution.unresolved:
        return "unresolved"
    return "resolved" if resolution.resolved else "not_applicable"


def _deterministic_answer(facts: dict, resolution) -> str:
    lines: list[str] = []
    if resolution.ambiguous:
        for ref, ids in resolution.ambiguous.items():
            names = resolution.ambiguous_customer_names.get(ref, [])
            lines.append(f"I found multiple active invoices matching {ref}. Please clarify which record you mean (candidate record IDs: {', '.join(map(str, ids))}; customers: {', '.join(names)}).")
    if resolution.unresolved:
        lines.append("I could not find an active, non-draft invoice for: " + ", ".join(resolution.unresolved) + ".")
    invoices = facts["invoices"]
    if invoices:
        for inv in invoices:
            lines.append(
                f"Invoice {inv['invoice_number']} for {inv['customer_name']}: "
                f"status {inv['status']}; total {inv['currency']} {inv['total_amount']}; "
                f"paid {inv['currency']} {inv['paid_amount']}; "
                f"outstanding {inv['currency']} {inv['outstanding_amount']}; "
                f"due {inv['due_date']}."
            )
    elif not resolution.ambiguous and not resolution.unresolved:
        lines.append("There are no active, non-draft invoices in the requested scope.")
    if facts["exceptions"]:
        lines.append(f"There are {len(facts['exceptions'])} verified exception(s) in this scope.")
        for exc in facts["exceptions"]:
            lines.append(f"{exc['type']} on {exc['entity_type']} record {exc['entity_id']}: {exc['title']}.")
    else:
        lines.append("No verified invoice exceptions were found in this scope.")
    return "\n".join(lines)


def query_assistant(db: Session, *, question: str, customer_name_hint: str | None = None) -> dict:
    facts = build_context(db, question=question, customer_name_hint=customer_name_hint)
    resolution = facts["resolution"]
    answer = _deterministic_answer(facts, resolution)
    eligible = eligible_template_keys(facts)
    # Ambiguity blocks all financial/exception summaries until the user clarifies.
    if resolution.ambiguous:
        clarification_lines = []
        for reference, ids in resolution.ambiguous.items():
            names = resolution.ambiguous_customer_names.get(reference, [])
            clarification_lines.append(
                f"I found multiple active invoices matching {reference}. Please clarify which record you mean "
                f"(candidate record IDs: {', '.join(map(str, ids))}; customers: {', '.join(names)})."
            )
        if resolution.unresolved:
            clarification_lines.append("I could not find an active, non-draft invoice for: " + ", ".join(resolution.unresolved) + ".")
        answer = "\n".join(clarification_lines)
        eligible = []
    selected = (select_template_keys(question=question, eligible_keys=eligible, facts={
        "scope": facts["scope"], "invoices": facts["invoices"], "exceptions": facts["exceptions"],
        "question_type": facts["question_type"],
    }) if eligible else [])
    model_used = bool(eligible) and selected is not None
    if selected is None:
        selected = eligible[:2]
    selected = validate_template_keys(selected, eligible)
    if selected:
        answer += "\n" + "\n".join(TEMPLATES[key] for key in selected)

    if resolution.ambiguous:
        # Do not expose any financial summaries until every ambiguous reference is clarified.
        answer = "\n".join(line for line in answer.splitlines() if not line.startswith("Invoice "))
        response_invoices = []
        response_exceptions = []
    else:
        response_invoices = facts["invoices"]
        response_exceptions = facts["exceptions"]
    return {
        "answer": answer,
        "grounding": {
            "scope": facts["scope"], "question_type": facts["question_type"],
            "invoice_references": facts["invoice_references"],
            "unresolved_references": resolution.unresolved,
            "ambiguous_references": resolution.ambiguous,
            "resolution_status": _resolution_status(resolution),
            "invoice_count": len(response_invoices), "exception_count": len(response_exceptions),
            "ambiguous_candidate_customers": resolution.ambiguous_customer_names,
        },
        "invoices": response_invoices, "exceptions": response_exceptions, "model_used": model_used,
    }
