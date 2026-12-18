"""Model exports.

Importing this module registers every model on `Base.metadata`, which is
what `init_db()` needs to call `create_all()` correctly.
"""
from app.models.action_draft import ActionDraft
from app.models.audit_event import AuditEvent
from app.models.document import Document
from app.models.invoice import Invoice
from app.models.payment_allocation import PaymentAllocation
from app.models.payment_transaction import PaymentTransaction

__all__ = [
    "Invoice",
    "PaymentTransaction",
    "PaymentAllocation",
    "Document",
    "ActionDraft",
    "AuditEvent",
]
