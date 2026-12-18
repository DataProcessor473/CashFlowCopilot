"""OCR dispatch — Phase 4.

Tesseract-based extraction with graceful degradation. Never raises.

Standardized extraction statuses:
  - pending          : not yet attempted (only in DocumentResponse schema default)
  - unavailable      : Tesseract not installed / not configured
  - unavailable_pdf  : PDF OCR is not supported in v1
  - extracted        : text was successfully extracted
  - failed           : OCR attempted but raised an error
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from app.core.config import settings

EXTRACTION_STATUSES = (
    "pending",
    "unavailable",
    "unavailable_pdf",
    "extracted",
    "failed",
)


def is_tesseract_available() -> bool:
    """True if a Tesseract binary is available (from settings or PATH)."""
    if settings.tesseract_cmd:
        return Path(settings.tesseract_cmd).exists()
    return shutil.which("tesseract") is not None


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": "unavailable", "reason": reason, "engine": None}


def _unavailable_pdf() -> dict[str, Any]:
    return {
        "status": "unavailable_pdf",
        "reason": "PDF OCR is not supported in v1; verify manually.",
        "engine": None,
    }


def _failed(reason: str) -> dict[str, Any]:
    return {"status": "failed", "reason": reason, "engine": None}


def extract_text(file_path: Path, extension: str) -> dict[str, Any]:
    """Attempt OCR extraction. Never raises.

    Returns a dict with at minimum:
      - status: one of EXTRACTION_STATUSES
      - engine: "tesseract" | None

    When status == "extracted", also includes:
      - raw_text: str
    """
    # PDFs — no pdf2image/poppler dependency in v1
    if extension == ".pdf":
        return _unavailable_pdf()

    # Images — check Tesseract
    if not is_tesseract_available():
        return _unavailable("Tesseract is not installed or not configured")

    try:
        import pytesseract
        from PIL import Image

        if settings.tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

        with Image.open(file_path) as img:
            text = pytesseract.image_to_string(img)

        return {
            "status": "extracted",
            "raw_text": text,
            "engine": "tesseract",
        }
    except Exception as exc:  # never raise from OCR
        return _failed(f"OCR failed: {type(exc).__name__}")
