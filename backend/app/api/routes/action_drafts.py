"""Human-reviewed action draft endpoints. Approval never sends externally."""
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.schemas.action_draft import ActionDraftCreate, ActionDraftPatch, ActionDraftResponse
from app.services import action_draft_service

router = APIRouter(prefix="/api/action-drafts", tags=["action-drafts"])

class ReviewRequest(BaseModel):
    reviewed_by: str | None = Field(default=None, max_length=128)

class ReviewResponse(BaseModel):
    draft: ActionDraftResponse
    sent: bool = False
    idempotent: bool = False

class DraftListResponse(BaseModel):
    items: list[ActionDraftResponse]
    total: int
    page: int
    page_size: int

@router.post("", response_model=ActionDraftResponse, status_code=status.HTTP_201_CREATED)
def create_action_draft(payload: ActionDraftCreate, db: Session = Depends(get_db)):
    return action_draft_service.create_draft(db, payload)

@router.get("", response_model=DraftListResponse)
def list_action_drafts(
    status_filter: str | None = Query(default=None, alias="status"),
    customer_name: str | None = Query(default=None),
    page: int = Query(default=1, ge=1), page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    items, total = action_draft_service.list_drafts(db, status=status_filter, customer_name=customer_name, page=page, page_size=page_size)
    return {"items": items, "total": total, "page": page, "page_size": page_size}

@router.get("/{draft_id}", response_model=ActionDraftResponse)
def get_action_draft(draft_id: int, db: Session = Depends(get_db)):
    return action_draft_service.get_draft(db, draft_id)

@router.patch("/{draft_id}", response_model=ActionDraftResponse)
def patch_action_draft(draft_id: int, payload: ActionDraftPatch, db: Session = Depends(get_db)):
    return action_draft_service.update_draft(db, draft_id, payload)

@router.post("/{draft_id}/approve", response_model=ReviewResponse)
def approve_action_draft(draft_id: int, payload: ReviewRequest | None = None, db: Session = Depends(get_db)):
    result = action_draft_service.approve_draft(db, draft_id, reviewed_by=payload.reviewed_by if payload else None)
    return result

@router.post("/{draft_id}/reject", response_model=ReviewResponse)
def reject_action_draft(draft_id: int, payload: ReviewRequest | None = None, db: Session = Depends(get_db)):
    result = action_draft_service.reject_draft(db, draft_id, reviewed_by=payload.reviewed_by if payload else None)
    return result
