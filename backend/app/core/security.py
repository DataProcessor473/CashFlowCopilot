"""File upload safety helpers — Phase 4.

All validation raises HTTPException with appropriate status codes.
No filesystem operations here beyond path inspection — actual writes
happen in the service.
"""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import HTTPException, status

from app.core.config import settings

ALLOWED_EXTENSIONS = frozenset({".pdf", ".png", ".jpg", ".jpeg"})

# Leading magic bytes for each allowed kind. We only inspect the start of the file.
MAGIC_BYTES = (
    (b"%PDF-", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
)

EXTENSION_TO_KIND = {
    ".pdf": "pdf",
    ".png": "png",
    ".jpg": "jpg",
    ".jpeg": "jpg",
}

EXTENSION_TO_MEDIA_TYPE = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


def get_extension(filename: str | None) -> str:
    """Lowercase extension with leading dot. Returns '' if none."""
    if not filename:
        return ""
    idx = filename.rfind(".")
    if idx == -1:
        return ""
    return filename[idx:].lower()


def validate_extension(extension: str) -> None:
    """Raise 415 if extension not in ALLOWED_EXTENSIONS."""
    if extension not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type. Allowed: {allowed}",
        )


def sniff_magic(content: bytes) -> str | None:
    """Return 'pdf' / 'png' / 'jpg' if magic bytes match, else None."""
    for marker, kind in MAGIC_BYTES:
        if content.startswith(marker):
            return kind
    return None


def validate_content(content: bytes, extension: str) -> None:
    """Ensure magic bytes match the extension's expected kind. Raise 415 otherwise."""
    if not content:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="File is empty",
        )
    expected_kind = EXTENSION_TO_KIND[extension]
    sniffed = sniff_magic(content)
    if sniffed is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="File content could not be identified as a supported type",
        )
    if sniffed != expected_kind:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"File content does not match extension {extension!r}",
        )


def safe_display_filename(original: str | None) -> str | None:
    """Sanitize a display filename for storage.

    - Keeps only the basename (no path separators)
    - Strips control characters and CR/LF (header-injection safety)
    - Caps length at settings.max_original_filename_length
    - Returns None if input is empty/None
    """
    if not original:
        return None
    name = original.replace("\\", "/").split("/")[-1]
    name = "".join(c for c in name if ord(c) >= 32 and c not in "\r\n")
    if not name:
        return None
    max_len = settings.max_original_filename_length
    if len(name) > max_len:
        ext = get_extension(name)
        stem_budget = max_len - len(ext)
        stem = name[:stem_budget] if stem_budget > 0 else ""
        name = stem + ext
    return name or None


def generate_safe_filename(extension: str) -> str:
    """Return a fresh UUID-based filename with the given extension."""
    return f"{uuid.uuid4().hex}{extension}"


def safe_upload_path(upload_dir: Path, file_path: str) -> Path:
    """Resolve file_path against upload_dir with traversal + symlink safety.

    Steps (fail-closed):
      1. file_path must be a bare filename (no separators, no '.'/'..')
      2. The candidate path itself must not be a symlink
      3. No intermediate component between upload_dir and candidate may be a symlink
      4. The resolved path must remain inside the resolved upload_dir

    Raises 404 on any violation (never reveals whether the failure is a
    traversal, symlink, or missing file).
    """
    if not file_path or "/" in file_path or "\\" in file_path or file_path in (".", ".."):
        raise HTTPException(status_code=404, detail="File not found")

    upload_root = upload_dir.resolve()
    candidate = upload_dir / file_path

    # Check symlink BEFORE resolving — resolve() follows symlinks, making
    # is_symlink() on the resolved path useless.
    if candidate.is_symlink():
        raise HTTPException(status_code=404, detail="File not found")

    # Walk intermediate components — a symlinked directory inside upload_dir
    # could redirect outside even if the final component isn't a symlink.
    relative = candidate.relative_to(upload_dir)
    current = upload_dir
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise HTTPException(status_code=404, detail="File not found")

    # Now safe to resolve
    resolved = candidate.resolve()
    if not resolved.is_relative_to(upload_root):
        raise HTTPException(status_code=404, detail="File not found")

    return resolved


def media_type_for_extension(extension: str) -> str:
    """Return the MIME type for a supported extension; fallback to octet-stream."""
    return EXTENSION_TO_MEDIA_TYPE.get(extension, "application/octet-stream")
