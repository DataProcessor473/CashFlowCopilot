"""CSV payment import tests — Sub-step 3.2."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app

TEST_DB_URL = "sqlite:///./test_cashflow_csv.db"

HEADER = "transaction_date,transaction_reference,description,payer_name,amount,currency,direction\n"


@pytest.fixture()
def api():
    engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False}, future=True)
    Base.metadata.drop_all(bind=engine)
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, autocommit=False, autoflush=False, class_=Session)
    session = TestSession()

    def override_get_db():
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    session.close()
    engine.dispose()
    import os
    try:
        os.remove("test_cashflow_csv.db")
    except OSError:
        pass


def _csv(*lines: str) -> bytes:
    return (HEADER + "".join(l + "\n" for l in lines)).encode("utf-8")


def _row(date_str: str, ref: str, desc: str, payer: str, amount: str, cur: str = "INR", direction: str = "in") -> str:
    return f"{date_str},{ref},{desc},{payer},{amount},{cur},{direction}"


# ---------- Happy path ----------


def test_import_valid_csv_accepts_all_rows(api):
    today = date.today().isoformat()
    content = _csv(
        _row(today, "REF-A", "Settlement", "Acme", "10000.00"),
        _row(today, "REF-B", "Settlement", "Beta", "20000.50"),
        _row(today, "REF-C", "Settlement", "Gamma", "0.99"),
    )
    r = api.post(
        "/api/payments/import",
        files={"file": ("payments.csv", content, "text/csv")},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_rows"] == 3
    assert body["accepted"] == 3
    assert body["rejected"] == 0
    assert all(item["status"] == "accepted" for item in body["results"])
    assert all(item["payment_id"] is not None for item in body["results"])

    # Verify persistence
    payments = api.get("/api/payments", params={"source": "csv"}).json()
    assert payments["total"] == 3
    amounts = sorted(p["amount"] for p in payments["items"])
    assert amounts == ["0.99", "10000.00", "20000.50"]
    assert all(p["import_batch_id"] == body["batch_id"] for p in payments["items"])


def test_import_stores_integer_paise(api):
    today = date.today().isoformat()
    content = _csv(_row(today, "REF-P", "", "Acme", "100000.00"))
    api.post("/api/payments/import", files={"file": ("p.csv", content, "text/csv")})

    from app.models.payment_transaction import PaymentTransaction

    gen = app.dependency_overrides[get_db]()
    session = next(gen)
    try:
        row = session.query(PaymentTransaction).first()
        assert row.amount_minor == 10_000_000
        assert isinstance(row.amount_minor, int)
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


# ---------- Row-level validation ----------


def test_bad_date_rejects_only_that_row(api):
    today = date.today().isoformat()
    content = _csv(
        _row("not-a-date", "REF-1", "", "Acme", "100.00"),
        _row(today, "REF-2", "", "Beta", "200.00"),
    )
    r = api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")})
    body = r.json()
    assert body["accepted"] == 1
    assert body["rejected"] == 1
    rej = [x for x in body["results"] if x["status"] == "rejected"][0]
    assert "transaction_date" in rej["reason"].lower()


def test_negative_amount_rejected(api):
    today = date.today().isoformat()
    content = _csv(_row(today, "REF-1", "", "Acme", "-50.00"))
    r = api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")})
    assert r.json()["rejected"] == 1
    assert "amount" in r.json()["results"][0]["reason"].lower()


def test_zero_amount_rejected(api):
    today = date.today().isoformat()
    content = _csv(_row(today, "REF-1", "", "Acme", "0"))
    r = api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")})
    assert r.json()["rejected"] == 1


def test_bad_direction_rejected(api):
    today = date.today().isoformat()
    content = _csv(_row(today, "REF-1", "", "Acme", "100.00", direction="sideways"))
    r = api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")})
    assert r.json()["rejected"] == 1
    assert "direction" in r.json()["results"][0]["reason"].lower()


def test_bad_currency_rejected(api):
    today = date.today().isoformat()
    content = _csv(_row(today, "REF-1", "", "Acme", "100.00", cur="RUPEE"))
    r = api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")})
    assert r.json()["rejected"] == 1
    assert "currency" in r.json()["results"][0]["reason"].lower()


def test_future_date_rejected(api):
    future = (date.today() + timedelta(days=10)).isoformat()
    content = _csv(_row(future, "REF-1", "", "Acme", "100.00"))
    r = api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")})
    assert r.json()["rejected"] == 1
    assert "future" in r.json()["results"][0]["reason"].lower()


def test_multiple_errors_in_one_row_are_combined(api):
    content = _csv(_row("bad-date", "REF-1", "", "Acme", "-5", cur="XX"))
    r = api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")})
    assert r.json()["rejected"] == 1
    reason = r.json()["results"][0]["reason"]
    # All three errors should be present in the combined reason
    assert "transaction_date" in reason.lower()
    assert "amount" in reason.lower()
    assert "currency" in reason.lower()


# ---------- Duplicates ----------


def test_csv_duplicate_of_existing_payment_rejected(api):
    today = date.today().isoformat()
    # Create one via manual endpoint first
    manual = {
        "transaction_reference": "REF-DUP",
        "transaction_date": today,
        "description": "Manual entry",
        "payer_name": "Acme",
        "amount": "5000.00",
        "currency": "INR",
        "direction": "in",
    }
    api.post("/api/payments", json=manual)

    # Now import a CSV with the same row
    content = _csv(_row(today, "REF-DUP", "Manual entry", "Acme", "5000.00"))
    r = api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")})
    body = r.json()
    assert body["accepted"] == 0
    assert body["rejected"] == 1
    assert "duplicate" in body["results"][0]["reason"].lower()


def test_duplicate_within_same_csv(api):
    today = date.today().isoformat()
    row = _row(today, "REF-SAME", "Settlement", "Acme", "1000.00")
    content = _csv(row, row)
    r = api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")})
    body = r.json()
    assert body["accepted"] == 1
    assert body["rejected"] == 1
    rej = [x for x in body["results"] if x["status"] == "rejected"][0]
    assert "same file" in rej["reason"].lower()


def test_no_reference_allows_similar_rows(api):
    """Without reference, two identical-looking rows are accepted (can't tell them apart)."""
    today = date.today().isoformat()
    row = _row(today, "", "", "Acme", "1000.00")
    content = _csv(row, row)
    r = api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")})
    body = r.json()
    assert body["accepted"] == 2
    assert body["rejected"] == 0


# ---------- File-level errors ----------


def test_wrong_header_returns_422(api):
    content = b"date,ref,desc,payer,amt,curr,dir\n2026-12-18,R,A,B,100,INR,in\n"
    r = api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")})
    assert r.status_code == 422
    assert "header" in r.json()["detail"].lower()


def test_empty_file_returns_422(api):
    r = api.post("/api/payments/import", files={"file": ("x.csv", b"", "text/csv")})
    assert r.status_code == 422


def test_non_utf8_file_returns_422(api):
    # Invalid UTF-8 bytes
    content = b"\xff\xfe\xfa\x00garbage"
    r = api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")})
    assert r.status_code == 422


def test_non_csv_extension_returns_415(api):
    content = _csv()
    r = api.post("/api/payments/import", files={"file": ("data.txt", content, "text/plain")})
    assert r.status_code == 415


def test_oversize_file_returns_413(api):
    """Craft a file that exceeds 1 MB."""
    today = date.today().isoformat()
    # Roughly 1.1 MB of CSV data
    big_row = _row(today, "REF", "x" * 1000, "Acme", "100.00")
    content = (HEADER + (big_row + "\n") * 1200).encode("utf-8")
    assert len(content) > 1_048_576
    r = api.post("/api/payments/import", files={"file": ("big.csv", content, "text/csv")})
    assert r.status_code == 413


# ---------- Audit ----------


def test_csv_import_writes_audit_event(api):
    today = date.today().isoformat()
    content = _csv(_row(today, "REF-A", "", "Acme", "100.00"))
    body = api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")}).json()

    from app.models.audit_event import AuditEvent

    gen = app.dependency_overrides[get_db]()
    session = next(gen)
    try:
        events = (
            session.query(AuditEvent)
            .filter(AuditEvent.action == "payments.csv_imported")
            .all()
        )
        assert len(events) == 1
        assert events[0].entity_id is None
        assert body["batch_id"] in (events[0].details_json or "")
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


# ---------- Invoice safety ----------


def test_csv_import_does_not_change_invoice_balances(api):
    today = date.today().isoformat()
    # Create an invoice
    inv = api.post(
        "/api/invoices",
        json={
            "invoice_number": "INV-SAFE",
            "customer_name": "Acme",
            "issue_date": today,
            "due_date": (date.today() + timedelta(days=30)).isoformat(),
            "total_amount": "100000.00",
        },
    ).json()
    # Import a matching payment via CSV
    content = _csv(_row(today, "REF-MATCH", "", "Acme", "40000.00"))
    api.post("/api/payments/import", files={"file": ("x.csv", content, "text/csv")})

    # Invoice should be unchanged (payment is unallocated)
    inv2 = api.get(f"/api/invoices/{inv['id']}").json()
    assert inv2["paid_amount"] == "0.00"
    assert inv2["outstanding_amount"] == "100000.00"
