"""Persistence helpers for ActionDraft."""
from __future__ import annotations
import json
from sqlalchemy.orm import Session
from app.models.action_draft import ActionDraft


def create(db: Session, **fields) -> ActionDraft:
    data = dict(fields)
    ids = data.pop("related_invoice_ids", [])
    draft = ActionDraft(**data, related_invoice_ids=json.dumps(ids))
    db.add(draft)
    db.flush()
    return draft


def get(db: Session, draft_id: int) -> ActionDraft | None:
    return db.get(ActionDraft, draft_id)


def list_filtered(db: Session, *, status: str | None, customer_name: str | None, page: int, page_size: int):
    q = db.query(ActionDraft)
    if status:
        q = q.filter(ActionDraft.status == status)
    if customer_name:
        q = q.filter(ActionDraft.customer_name.ilike(customer_name))
    total = q.count()
    items = q.order_by(ActionDraft.created_at.desc(), ActionDraft.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return items, total


def decode_invoice_ids(draft: ActionDraft) -> list[int]:
    try:
        value = json.loads(draft.related_invoice_ids or "[]")
        return [int(x) for x in value] if isinstance(value, list) else []
    except (ValueError, TypeError):
        return []
