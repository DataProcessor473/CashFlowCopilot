"""Grounded assistant query endpoint."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.schemas.assistant import AssistantQueryRequest, AssistantQueryResponse
from app.services.assistant_service import query_assistant

router = APIRouter(prefix="/api/assistant", tags=["assistant"])

@router.post("/query", response_model=AssistantQueryResponse)
def assistant_query(payload: AssistantQueryRequest, db: Session = Depends(get_db)):
    return query_assistant(db, question=payload.question, customer_name_hint=payload.customer_name_hint)
