"""Audit repository."""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

from app.models.audit_event import AuditEvent


def create(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: int | None,
    actor: str = "system",
    details: dict | None = None,
) -> AuditEvent:
    evt = AuditEvent(
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details_json=json.dumps(details) if details is not None else None,
    )
    db.add(evt)
    return evt


def list_for_entity(
    db: Session, *, entity_type: str, entity_id: int, limit: int = 100
) -> list[AuditEvent]:
    return (
        db.query(AuditEvent)
        .filter(AuditEvent.entity_type == entity_type, AuditEvent.entity_id == entity_id)
        .order_by(AuditEvent.created_at.desc())
        .limit(limit)
        .all()
    )
