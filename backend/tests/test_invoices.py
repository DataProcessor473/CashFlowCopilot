"""Invoice CRUD and validation tests."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app

# Use an in-memory SQLite for every test — isolates tests from the real DB.
TEST_DB_URL = "sqlite:///./test_cashflow.db"


@pytest.fixture()
def db():
    engine = create_engine(
        TEST_DB_URL, connect_args={"check_same_thread": False}, future=True
    )
    Base.metadata.drop_all(bind=engine)
    # Ensure models are registered before create_all
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, autocommit=False, autoflush=False, class_=Session)
    session = TestSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
        import os
        try:
            os.remove("test_cashflow.db")
        except OSError:
            pass


@pytest.fixture()
def api(db):
    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _payload(**overrides):
    today = date.today()
    base = {
        "invoice_number": "INV-0001",
        "customer_name": "Acme Distributors",
        "issue_date": today.isoformat(),
        "due_date": (today + timedelta(days=30)).isoformat(),
        "currency": "INR",
        "total_amount": "100000.00",
    }
    base.update(overrides)
    return base


def test_create_invoice(api):
    r = api.post("/api/invoices", json=_payload())
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["invoice_number"] == "INV-0001"
    assert body["customer_name"] == "Acme Distributors"
    assert body["total_amount"] == "100000.00"
    assert body["paid_amount"] == "0.00"
    assert body["outstanding_amount"] == "100000.00"
    assert body["status"] in {"Unpaid", "Overdue"}
    assert body["source"] == "manual"


def test_duplicate_invoice_rejected(api):
    api.post("/api/invoices", json=_payload())
    r = api.post("/api/invoices", json=_payload())
    assert r.status_code == 409
    assert "Duplicate invoice candidate" in r.json()["detail"]


def test_due_date_before_issue_date_rejected(api):
    today = date.today()
    bad = _payload(
        issue_date=today.isoformat(),
        due_date=(today - timedelta(days=1)).isoformat(),
    )
    r = api.post("/api/invoices", json=bad)
    assert r.status_code == 422


def test_get_invoice_404(api):
    r = api.get("/api/invoices/9999")
    assert r.status_code == 404


def test_update_invoice(api):
    r = api.post("/api/invoices", json=_payload())
    iid = r.json()["id"]
    r2 = api.patch(f"/api/invoices/{iid}", json={"notes": "Urgent follow-up"})
    assert r2.status_code == 200
    assert r2.json()["notes"] == "Urgent follow-up"


def test_archive_invoice_and_hide_from_default_list(api):
    r = api.post("/api/invoices", json=_payload())
    iid = r.json()["id"]
    r2 = api.post(f"/api/invoices/{iid}/archive")
    assert r2.status_code == 200
    assert r2.json()["archived_at"] is not None

    r3 = api.get("/api/invoices")
    assert r3.status_code == 200
    assert r3.json()["total"] == 0

    r4 = api.get("/api/invoices", params={"archived": True})
    assert r4.json()["total"] == 1


def test_cannot_update_archived_invoice(api):
    r = api.post("/api/invoices", json=_payload())
    iid = r.json()["id"]
    api.post(f"/api/invoices/{iid}/archive")
    r2 = api.patch(f"/api/invoices/{iid}", json={"notes": "nope"})
    assert r2.status_code == 409


def test_list_with_status_filter(api):
    today = date.today()
    # One future-due invoice -> Unpaid
    api.post(
        "/api/invoices",
        json=_payload(
            invoice_number="INV-UNPAID",
            due_date=(today + timedelta(days=30)).isoformat(),
        ),
    )
    # One past-due invoice -> Overdue
    api.post(
        "/api/invoices",
        json=_payload(
            invoice_number="INV-OVERDUE",
            issue_date=(today - timedelta(days=60)).isoformat(),
            due_date=(today - timedelta(days=10)).isoformat(),
        ),
    )
    r = api.get("/api/invoices", params={"status": "Overdue"})
    assert r.json()["total"] == 1
    assert r.json()["items"][0]["invoice_number"] == "INV-OVERDUE"
