"""Strict CSV parser for payment imports.

Approved CSV columns (in order):
    transaction_date,transaction_reference,description,payer_name,amount,currency,direction

The parser does NOT raise on bad rows. It yields a per-row result so the
caller can record every row as accepted or rejected with a clear reason.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

REQUIRED_COLUMNS = (
    "transaction_date",
    "transaction_reference",
    "description",
    "payer_name",
    "amount",
    "currency",
    "direction",
)


@dataclass
class ParsedRow:
    """One parsed row after CSV parsing (fields may still fail validation)."""

    row: int
    data: dict[str, str]


@dataclass
class ParseOutcome:
    """Result of parsing the whole CSV."""

    rows: list[ParsedRow] = field(default_factory=list)
    schema_error: str | None = None  # set if header is wrong / file unusable


def parse_csv_bytes(raw: bytes) -> ParseOutcome:
    """Parse CSV bytes. Returns rows + optional schema error.

    Raises nothing for bad content; the caller decides how to record it.
    """
    outcome = ParseOutcome()

    try:
        text = raw.decode("utf-8-sig")  # handles BOM from Excel exports
    except UnicodeDecodeError:
        outcome.schema_error = "File is not valid UTF-8 text."
        return outcome

    if not text.strip():
        outcome.schema_error = "File is empty."
        return outcome

    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        outcome.schema_error = "File has no header row."
        return outcome

    header_clean = [h.strip().lower() for h in header]
    if tuple(header_clean) != REQUIRED_COLUMNS:
        outcome.schema_error = (
            "CSV header must be exactly: "
            + ",".join(REQUIRED_COLUMNS)
            + f" (got: {','.join(header_clean)})"
        )
        return outcome

    for row_number, raw_row in enumerate(reader, start=2):
        # Skip completely empty lines (trailing newline etc.)
        if not raw_row or all(not cell.strip() for cell in raw_row):
            continue
        # Pad short rows with empty strings so column validation can run
        if len(raw_row) < len(REQUIRED_COLUMNS):
            raw_row = list(raw_row) + [""] * (len(REQUIRED_COLUMNS) - len(raw_row))
        data = {
            column: (raw_row[i].strip() if i < len(raw_row) else "")
            for i, column in enumerate(REQUIRED_COLUMNS)
        }
        outcome.rows.append(ParsedRow(row=row_number, data=data))

    return outcome


# ---- per-field validators used by the service ----


def parse_date(value: str) -> tuple[date | None, str | None]:
    """Accept YYYY-MM-DD only. Returns (date, error)."""
    if not value:
        return None, "transaction_date is required"
    try:
        return datetime.strptime(value, "%Y-%m-%d").date(), None
    except ValueError:
        return None, f"invalid transaction_date '{value}' (expected YYYY-MM-DD)"


def parse_amount(value: str) -> tuple[Decimal | None, str | None]:
    """Parse an amount string into Decimal. Must be positive."""
    if not value:
        return None, "amount is required"
    try:
        d = Decimal(value)
    except InvalidOperation:
        return None, f"invalid amount '{value}'"
    if d <= 0:
        return None, f"amount must be greater than zero (got '{value}')"
    return d, None


def parse_currency(value: str) -> tuple[str | None, str | None]:
    """Three-letter uppercase currency. Empty -> default INR."""
    if not value:
        return "INR", None
    if len(value) != 3 or not value.isalpha():
        return None, f"invalid currency '{value}' (expected 3 letters)"
    return value.upper(), None


def parse_direction(value: str) -> tuple[str | None, str | None]:
    """'in' or 'out'. Empty -> default 'in'."""
    if not value:
        return "in", None
    v = value.lower()
    if v not in ("in", "out"):
        return None, f"invalid direction '{value}' (expected 'in' or 'out')"
    return v, None
