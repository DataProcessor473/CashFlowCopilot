"""Money handling: integer minor units (paise) internally, Decimal at the edges.

Rule (rules.md §3.2): never use binary floating-point for money.
Convention (R1/R10 decisions):
  - Database stores integers in minor units (e.g. 10000000 = ₹1,00,000.00).
  - API accepts and returns Decimal strings (e.g. "100000.00").
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

MINOR_UNIT = Decimal("0.01")  # paise


def to_minor(amount: Decimal | str | int) -> int:
    """Convert a major-unit amount to integer minor units.

    Examples:
        to_minor("100000.00") -> 10000000
        to_minor(Decimal("0.50")) -> 50
        to_minor(1) -> 100
    """
    d = Decimal(str(amount))
    return int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def from_minor(minor: int) -> Decimal:
    """Convert integer minor units back to a major-unit Decimal.

    Examples:
        from_minor(10000000) -> Decimal("100000.00")
        from_minor(50) -> Decimal("0.50")
    """
    return (Decimal(int(minor)) / Decimal(100)).quantize(MINOR_UNIT)


def fmt(minor: int) -> str:
    """Format minor units as a fixed two-decimal string for API responses."""
    return f"{from_minor(minor):.2f}"
