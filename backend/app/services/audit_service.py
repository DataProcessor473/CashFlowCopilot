"""Audit service — thin wrapper around audit_repo."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.repositories import audit_repo


def record(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: int | None,
    actor: str = "system",
    details: dict | None = None,
) -> None:
    audit_repo.create(
        db,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        actor=actor,
        details=details,
    )
