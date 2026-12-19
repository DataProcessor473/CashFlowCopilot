"""OCR dispatch — Phase 4.

Tesseract-based extraction with graceful degradation. Never raises.

Supported languages:
  - eng, mar, hin
  - eng+mar, eng+hin, eng+mar+hin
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

SUPPORTED_OCR_LANGUAGES = (
    "eng",
    "mar",
    "hin",
    "eng+mar",
    "eng+hin",
    "eng+mar+hin",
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


def extract_text(
    file_path: Path,
    extension: str,
    language: str | None = None,
) -> dict[str, Any]:
    """Attempt OCR extraction using the requested language. Never raises.

    Existing two-argument calls remain supported.
    """
    selected_language = language or settings.tesseract_lang

    if selected_language not in SUPPORTED_OCR_LANGUAGES:
        return _failed("Unsupported OCR language")

    if extension == ".pdf":
        result = _unavailable_pdf()
        result["language"] = selected_language
        return result

    if not is_tesseract_available():
        result = _unavailable("Tesseract is not installed or not configured")
        result["language"] = selected_language
        return result

    try:
        import pytesseract
        from PIL import Image

        if settings.tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

        with Image.open(file_path) as img:
            text = pytesseract.image_to_string(
                img,
                lang=selected_language,
            )

        return {
            "status": "extracted",
            "raw_text": text,
            "engine": "tesseract",
            "language": selected_language,
        }
    except Exception as exc:
        result = _failed(f"OCR failed: {type(exc).__name__}")
        result["language"] = selected_language
        return result
