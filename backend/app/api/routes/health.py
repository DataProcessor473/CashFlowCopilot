"""Health endpoint: proves the stack works end to end.

Probes each dependency independently so the frontend can tell what's up:
  - database: can we run a trivial query?
  - ollama:   is the local LLM service reachable?
  - ocr:      is Tesseract available on PATH (or TESSERACT_CMD)?
"""
from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db

router = APIRouter(prefix="/api", tags=["health"])


def _check_database(db: Session) -> str:
    try:
        db.execute(text("SELECT 1"))
        return "ok"
    except Exception:
        return "error"


def _check_ollama() -> str:
    """Quick reachability probe. 'unknown' if no HTTP call is attempted."""
    try:
        import httpx

        r = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=1.0)
        return "ok" if r.status_code == 200 else "error"
    except Exception:
        return "unavailable"


def _check_ocr() -> str:
    cmd = settings.tesseract_cmd or shutil.which("tesseract")
    if cmd and Path(cmd).exists():
        return "ok"
    return "unavailable"


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    """Return per-dependency status. Always HTTP 200 if the app is up."""
    return {
        "status": "ok",
        "version": settings.app_version,
        "environment": settings.environment,
        "database": _check_database(db),
        "ollama": _check_ollama(),
        "ocr": _check_ocr(),
    }
