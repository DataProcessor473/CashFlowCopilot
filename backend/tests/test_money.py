"""Money conversion tests (rules.md §3.2 — no float)."""
from decimal import Decimal

import pytest

from app.core.money import fmt, from_minor, to_minor


@pytest.mark.parametrize(
    "major, expected_minor",
    [
        ("100000.00", 10000000),
        ("0.01", 1),
        ("0.50", 50),
        ("1", 100),
        (Decimal("1234.56"), 123456),
        (0, 0),
    ],
)
def test_to_minor(major, expected_minor):
    assert to_minor(major) == expected_minor


@pytest.mark.parametrize(
    "minor, expected",
    [
        (10000000, Decimal("100000.00")),
        (1, Decimal("0.01")),
        (50, Decimal("0.50")),
        (0, Decimal("0.00")),
    ],
)
def test_from_minor(minor, expected):
    assert from_minor(minor) == expected


def test_roundtrip():
    for amount in ["100000.00", "0.01", "1234.56", "0.99"]:
        assert from_minor(to_minor(amount)) == Decimal(amount)


def test_fmt():
    assert fmt(10000000) == "100000.00"
    assert fmt(1) == "0.01"
