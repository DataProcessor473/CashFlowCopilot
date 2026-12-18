"""Payment endpoint tests — Sub-step 3.1 (manual payments only)."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app

TEST_DB_URL = "sqlite:///./test_cashflow_payments.db"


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
        os.remove("test_cashflow_payments.db")
    except OSError:
        pass


def _payload(**overrides):
    base = {
        "transaction_reference": "REF-001",
        "transaction_date": date.today().isoformat(),
        "description": "Invoice settlement",
        "payer_name": "Acme Distributors",
        "amount": "40000.00",
        "currency": "INR",
        "direction": "in",
    }
    base.update(overrides)
    return base


# ---------- Create ----------


def test_create_payment_happy_path(api):
    r = api.post("/api/payments", json=_payload())
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["transaction_reference"] == "REF-001"
    assert body["payer_name"] == "Acme Distributors"
    assert body["amount"] == "40000.00"
    assert body["currency"] == "INR"
    assert body["direction"] == "in"
    assert body["source"] == "manual"
    assert body["import_batch_id"] is None
    assert body["id"] >= 1


def test_payment_stores_integer_paise(api, monkeypatch=None):
    """Money must be stored in paise (int), never float. Check DB directly."""
    r = api.post("/api/payments", json=_payload(amount="100000.00"))
    assert r.status_code == 201

    from app.core.database import get_db as real_get_db  # noqa: F401
    from app.models.payment_transaction import PaymentTransaction

    # Use the same test session via the override
    gen = app.dependency_overrides[get_db]()
    session = next(gen)
    try:
        row = session.query(PaymentTransaction).first()
        assert row.amount_minor == 10_000_000  # 100000.00 * 100
        assert isinstance(row.amount_minor, int)
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


def test_amount_zero_rejected(api):
    r = api.post("/api/payments", json=_payload(amount="0"))
    assert r.status_code == 422


def test_amount_negative_rejected(api):
    r = api.post("/api/payments", json=_payload(amount="-100"))
    assert r.status_code == 422


def test_amount_not_numeric_rejected(api):
    r = api.post("/api/payments", json=_payload(amount="abc"))
    assert r.status_code == 422


def test_direction_invalid_rejected(api):
    r = api.post("/api/payments", json=_payload(direction="sideways"))
    assert r.status_code == 422


def test_future_date_rejected(api):
    future = (date.today() + timedelta(days=10)).isoformat()
    r = api.post("/api/payments", json=_payload(transaction_date=future))
    assert r.status_code == 422
    assert "future" in r.json()["detail"].lower()


def test_duplicate_payment_rejected(api):
    r1 = api.post("/api/payments", json=_payload())
    assert r1.status_code == 201
    r2 = api.post("/api/payments", json=_payload())
    assert r2.status_code == 409
    assert "Duplicate payment" in r2.json()["detail"]


def test_different_reference_same_amount_allowed(api):
    api.post("/api/payments", json=_payload(transaction_reference="REF-001"))
    r = api.post("/api/payments", json=_payload(transaction_reference="REF-002"))
    assert r.status_code == 201


def test_same_amount_no_reference_allowed(api):
    """No reference -> cannot be classified as duplicate."""
    payload1 = _payload(transaction_reference=None)
    payload2 = _payload(transaction_reference=None)
    assert api.post("/api/payments", json=payload1).status_code == 201
    assert api.post("/api/payments", json=payload2).status_code == 201


# ---------- List ----------


def test_list_empty(api):
    r = api.get("/api/payments")
    assert r.status_code == 200
    assert r.json() == {"items": [], "total": 0, "page": 1, "page_size": 50}


def test_list_and_filter(api):
    api.post("/api/payments", json=_payload(transaction_reference="IN-1", payer_name="Acme", direction="in"))
    api.post("/api/payments", json=_payload(transaction_reference="IN-2", payer_name="Beta", direction="in"))
    api.post("/api/payments", json=_payload(transaction_reference="OUT-1", payer_name="Acme", direction="out"))

    r_all = api.get("/api/payments")
    assert r_all.json()["total"] == 3

    r_in = api.get("/api/payments", params={"direction": "in"})
    assert r_in.json()["total"] == 2

    r_acme = api.get("/api/payments", params={"payer_name": "Acme"})
    assert r_acme.json()["total"] == 2

    r_in_acme = api.get("/api/payments", params={"direction": "in", "payer_name": "Acme"})
    assert r_in_acme.json()["total"] == 1


def test_list_pagination(api):
    for i in range(5):
        api.post(
            "/api/payments",
            json=_payload(transaction_reference=f"REF-{i}", transaction_date=date.today().isoformat()),
        )
    r = api.get("/api/payments", params={"page": 1, "page_size": 2})
    assert r.json()["total"] == 5
    assert len(r.json()["items"]) == 2
    assert r.json()["page"] == 1
    assert r.json()["page_size"] == 2


# ---------- Get single ----------


def test_get_payment(api):
    created = api.post("/api/payments", json=_payload()).json()
    r = api.get(f"/api/payments/{created['id']}")
    assert r.status_code == 200
    assert r.json()["id"] == created["id"]


def test_get_payment_404(api):
    r = api.get("/api/payments/9999")
    assert r.status_code == 404


# ---------- Audit ----------


def test_audit_event_written(api):
    created = api.post("/api/payments", json=_payload()).json()
    from app.models.audit_event import AuditEvent

    gen = app.dependency_overrides[get_db]()
    session = next(gen)
    try:
        events = (
            session.query(AuditEvent)
            .filter(AuditEvent.action == "payment.created", AuditEvent.entity_id == created["id"])
            .all()
        )
        assert len(events) == 1
        assert events[0].entity_type == "PaymentTransaction"
    finally:
        try:
            next(gen)
        except StopIteration:
            pass
