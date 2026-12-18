"""Customer aggregation tests (Option A)."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

import pytest

from app.core.database import Base, get_db
from app.main import app

TEST_DB_URL = "sqlite:///./test_cashflow_customers.db"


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
        os.remove("test_cashflow_customers.db")
    except OSError:
        pass


def _inv(number: str, customer: str, amount: str = "100000.00"):
    today = date.today()
    return {
        "invoice_number": number,
        "customer_name": customer,
        "issue_date": today.isoformat(),
        "due_date": (today + timedelta(days=30)).isoformat(),
        "total_amount": amount,
    }


def test_customers_aggregated(api):
    api.post("/api/invoices", json=_inv("A-1", "Acme", "100000.00"))
    api.post("/api/invoices", json=_inv("A-2", "Acme", "50000.00"))
    api.post("/api/invoices", json=_inv("B-1", "Beta Corp", "25000.00"))

    r = api.get("/api/customers")
    assert r.status_code == 200
    rows = {row["name"]: row for row in r.json()}

    assert rows["Acme"]["invoice_count"] == 2
    assert rows["Acme"]["total_invoiced"] == "150000.00"
    assert rows["Acme"]["total_outstanding"] == "150000.00"

    assert rows["Beta Corp"]["invoice_count"] == 1
    assert rows["Beta Corp"]["total_invoiced"] == "25000.00"


def test_archived_invoices_excluded_from_customer_summary(api):
    r = api.post("/api/invoices", json=_inv("A-1", "Acme"))
    api.post(f"/api/invoices/{r.json()['id']}/archive")
    r2 = api.get("/api/customers")
    assert r2.json() == []
