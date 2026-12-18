"""Shared repository helpers."""
from __future__ import annotations

from typing import Any


def apply_pagination(query, page: int, page_size: int):
    """Return (items_query, total) — runs a count, then applies slice."""
    total = query.count()
    page = max(page, 1)
    page_size = max(min(page_size, 200), 1)
    items = query.limit(page_size).offset((page - 1) * page_size).all()
    return items, total
