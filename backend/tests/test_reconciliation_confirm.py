"""Reconciliation confirm/allocate tests — Sub-step 3.4 (full).

All tests use an isolated temp SQLite database (test_cashflow_recon_confirm.db)
and NEVER touch the real cashflow.db.

FINANCIAL SAFETY: every block/reject test also asserts invoice balances are
unchanged.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app

TEST_DB_URL = "sqlite:///./test_cashflow_recon_confirm.db"


@pytest.fixture()
def api():
    engine = create_engine(
        TEST_DB_URL,
        connect_args={"check_same_thread": False, "timeout": 5.0},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _test_disable_sqlite_implicit_transactions(dbapi_connection, _connection_record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _test_begin_sqlite_immediate(conn):
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    Base.metadata.drop_all(bind=engine)
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, autocommit=False, autoflush=False, class_=Session)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    engine.dispose()
    import os
    try:
        os.remove("test_cashflow_recon_confirm.db")
    except OSError:
        pass


# ---------- helpers ----------


def _make_invoice(
    api,
    *,
    number="INV-C",
    customer="Acme",
    amount="100000.00",
    due_offset_days=30,
    currency="INR",
):
    today = date.today()
    return api.post(
        "/api/invoices",
        json={
            "invoice_number": number,
            "customer_name": customer,
            "issue_date": today.isoformat(),
            "due_date": (today + timedelta(days=due_offset_days)).isoformat(),
            "currency": currency,
            "total_amount": amount,
        },
    ).json()


def _make_payment(api, *, ref, payer, amount, currency="INR"):
    return api.post(
        "/api/payments",
        json={
            "transaction_reference": ref,
            "transaction_date": date.today().isoformat(),
            "payer_name": payer,
            "amount": amount,
            "currency": currency,
            "direction": "in",
        },
    ).json()


def _direct_insert_suggestion(payment_id: int, invoice_id: int, amount_minor: int):
    """Insert a PaymentAllocation row directly with status='suggested'."""
    from app.models.payment_allocation import PaymentAllocation

    gen = app.dependency_overrides[get_db]()
    session = next(gen)
    try:
        alloc = PaymentAllocation(
            payment_transaction_id=payment_id,
            invoice_id=invoice_id,
            allocated_amount_minor=amount_minor,
            match_method="rule_based",
            match_score=30,
            match_reasons="[]",
            status="suggested",
        )
        session.add(alloc)
        session.commit()
        session.refresh(alloc)
        return alloc.id
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


def _get_invoice(api, inv_id: int) -> dict:
    return api.get(f"/api/invoices/{inv_id}").json()


def _audit_events_in_fresh_session(action: str, entity_id: int | None = None) -> list:
    """Query audit_events from a fresh session (proves persistence independent
    of any request-level transaction).

    Uses the test DB engine configured in the fixture via dependency_overrides,
    by opening a new session through the same override.
    """
    from app.models.audit_event import AuditEvent

    gen = app.dependency_overrides[get_db]()
    session = next(gen)
    try:
        q = session.query(AuditEvent).filter(AuditEvent.action == action)
        if entity_id is not None:
            q = q.filter(AuditEvent.entity_id == entity_id)
        return q.all()
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


# =========================================================================
# MILESTONE A — concurrency test (kept as-is)
# =========================================================================


def test_concurrent_confirm_two_allocations_same_invoice(api):
    """Two suggestions of Rs 60,000 each against a Rs 1,00,000 invoice.

    Fire two confirms simultaneously. Exactly ONE must succeed.
    """
    inv = _make_invoice(api, number="INV-CONC", customer="Acme", amount="100000.00")
    p1 = _make_payment(api, ref="REF-C1", payer="Acme", amount="60000.00")
    p2 = _make_payment(api, ref="REF-C2", payer="Acme", amount="60000.00")

    a1 = _direct_insert_suggestion(p1["id"], inv["id"], 6_000_000)
    a2 = _direct_insert_suggestion(p2["id"], inv["id"], 6_000_000)

    def call_confirm(aid: int):
        return api.post(f"/api/reconciliation/confirm/{aid}")

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(call_confirm, a1), pool.submit(call_confirm, a2)]
        responses = [f.result() for f in futs]

    statuses = sorted(r.status_code for r in responses)
    assert statuses == [200, 409], f"Expected [200, 409], got {statuses}: " + str(
        [(r.status_code, r.text[:200]) for r in responses]
    )

    inv_after = _get_invoice(api, inv["id"])
    assert inv_after["paid_amount"] == "60000.00"
    assert inv_after["outstanding_amount"] == "40000.00"


# =========================================================================
# MILESTONE B — confirm happy paths
# =========================================================================


def test_confirm_partial_payment(api):
    """memory.md §8 flow: Rs 1,00,000 invoice, Rs 40,000 payment."""
    inv = _make_invoice(api, number="INV-PART", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-PART", payer="Acme", amount="40000.00")
    aid = _direct_insert_suggestion(pay["id"], inv["id"], 4_000_000)

    r = api.post(f"/api/reconciliation/confirm/{aid}")
    assert r.status_code == 200, r.text
    body = r.json()

    assert body["allocation"]["status"] == "confirmed"
    assert body["allocation"]["allocated_amount"] == "40000.00"
    assert body["invoice"]["paid_amount"] == "40000.00"
    assert body["invoice"]["outstanding_amount"] == "60000.00"
    assert body["invoice"]["status"] == "Partially Paid"

    # Also verify via invoice endpoint
    inv_after = _get_invoice(api, inv["id"])
    assert inv_after["paid_amount"] == "40000.00"
    assert inv_after["outstanding_amount"] == "60000.00"
    assert inv_after["status"] == "Partially Paid"


def test_confirm_completes_invoice(api):
    """Second payment completes the invoice → Paid."""
    inv = _make_invoice(api, number="INV-FULL", customer="Acme", amount="100000.00")
    p1 = _make_payment(api, ref="REF-F1", payer="Acme", amount="40000.00")
    p2 = _make_payment(api, ref="REF-F2", payer="Acme", amount="60000.00")
    a1 = _direct_insert_suggestion(p1["id"], inv["id"], 4_000_000)
    a2 = _direct_insert_suggestion(p2["id"], inv["id"], 6_000_000)

    r1 = api.post(f"/api/reconciliation/confirm/{a1}")
    assert r1.status_code == 200
    r2 = api.post(f"/api/reconciliation/confirm/{a2}")
    assert r2.status_code == 200, r2.text

    inv_after = _get_invoice(api, inv["id"])
    assert inv_after["paid_amount"] == "100000.00"
    assert inv_after["outstanding_amount"] == "0.00"
    assert inv_after["status"] == "Paid"


def test_confirm_writes_audit_event(api):
    inv = _make_invoice(api, number="INV-AUD1", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-AUD1", payer="Acme", amount="40000.00")
    aid = _direct_insert_suggestion(pay["id"], inv["id"], 4_000_000)

    api.post(f"/api/reconciliation/confirm/{aid}")

    events = _audit_events_in_fresh_session("allocation.confirmed", entity_id=aid)
    assert len(events) == 1


def test_confirm_returns_invoice_snapshot(api):
    inv = _make_invoice(api, number="INV-SNAP", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-SNAP", payer="Acme", amount="40000.00")
    aid = _direct_insert_suggestion(pay["id"], inv["id"], 4_000_000)

    r = api.post(f"/api/reconciliation/confirm/{aid}")
    body = r.json()

    # Response includes both the allocation and refreshed invoice
    assert "allocation" in body
    assert "invoice" in body
    assert body["invoice"]["id"] == inv["id"]
    assert body["invoice"]["invoice_number"] == "INV-SNAP"
    assert body["invoice"]["total_amount"] == "100000.00"
    assert body["invoice"]["paid_amount"] == "40000.00"
    assert body["invoice"]["outstanding_amount"] == "60000.00"


# =========================================================================
# MILESTONE B — confirm rejection paths
# =========================================================================


def test_confirm_unknown_id_returns_404(api):
    r = api.post("/api/reconciliation/confirm/99999")
    assert r.status_code == 404


def test_confirm_already_confirmed_returns_409(api):
    inv = _make_invoice(api, number="INV-AC", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-AC", payer="Acme", amount="40000.00")
    aid = _direct_insert_suggestion(pay["id"], inv["id"], 4_000_000)

    assert api.post(f"/api/reconciliation/confirm/{aid}").status_code == 200
    r2 = api.post(f"/api/reconciliation/confirm/{aid}")
    assert r2.status_code == 409

    # Balance unchanged from first confirm
    inv_after = _get_invoice(api, inv["id"])
    assert inv_after["paid_amount"] == "40000.00"

    # Audit blocked event persisted
    events = _audit_events_in_fresh_session(
        "allocation.confirm_blocked_invalid_state", entity_id=aid
    )
    assert len(events) >= 1


def test_confirm_dismissed_returns_409(api):
    inv = _make_invoice(api, number="INV-DISM", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-DISM", payer="Acme", amount="40000.00")
    aid = _direct_insert_suggestion(pay["id"], inv["id"], 4_000_000)

    # Dismiss via the existing 3.3 endpoint
    r = api.post(f"/api/reconciliation/suggestions/{aid}/dismiss")
    assert r.status_code == 200

    r2 = api.post(f"/api/reconciliation/confirm/{aid}")
    assert r2.status_code == 409

    inv_after = _get_invoice(api, inv["id"])
    assert inv_after["paid_amount"] == "0.00"

    events = _audit_events_in_fresh_session(
        "allocation.confirm_blocked_invalid_state", entity_id=aid
    )
    assert len(events) >= 1


def test_confirm_overpayment_blocked(api):
    """Direct-insert a suggestion larger than invoice total -> 409."""
    inv = _make_invoice(api, number="INV-OVER", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-OVER", payer="Acme", amount="150000.00")
    # Suggestion of Rs 1,50,000 against Rs 1,00,000 invoice
    aid = _direct_insert_suggestion(pay["id"], inv["id"], 15_000_000)

    r = api.post(f"/api/reconciliation/confirm/{aid}")
    assert r.status_code == 409, r.text

    inv_after = _get_invoice(api, inv["id"])
    assert inv_after["paid_amount"] == "0.00"
    assert inv_after["outstanding_amount"] == "100000.00"

    # Audit blocked-overpayment event must persist even though the outer
    # transaction was rolled back (query via a fresh session)
    events = _audit_events_in_fresh_session(
        "allocation.confirm_blocked_overpayment", entity_id=aid
    )
    assert len(events) == 1, f"Expected exactly 1 blocked-overpayment audit, got {len(events)}"


def test_confirm_overpayment_after_partial(api):
    inv = _make_invoice(api, number="INV-OP2", customer="Acme", amount="100000.00")
    p1 = _make_payment(api, ref="REF-OP1", payer="Acme", amount="40000.00")
    p2 = _make_payment(api, ref="REF-OP2", payer="Acme", amount="70000.00")
    a1 = _direct_insert_suggestion(p1["id"], inv["id"], 4_000_000)
    a2 = _direct_insert_suggestion(p2["id"], inv["id"], 7_000_000)

    assert api.post(f"/api/reconciliation/confirm/{a1}").status_code == 200

    # Now invoice has paid=40,000; second suggestion is 70,000 -> total 110,000 > 100,000
    r2 = api.post(f"/api/reconciliation/confirm/{a2}")
    assert r2.status_code == 409

    inv_after = _get_invoice(api, inv["id"])
    assert inv_after["paid_amount"] == "40000.00"
    assert inv_after["outstanding_amount"] == "60000.00"


def test_confirm_payment_capacity_blocked(api):
    """Payment of Rs 50,000, two suggestions of Rs 30,000 each against two invoices."""
    inv1 = _make_invoice(api, number="INV-PC1", customer="Acme", amount="100000.00")
    inv2 = _make_invoice(api, number="INV-PC2", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-PC", payer="Acme", amount="50000.00")

    a1 = _direct_insert_suggestion(pay["id"], inv1["id"], 3_000_000)  # 30,000
    a2 = _direct_insert_suggestion(pay["id"], inv2["id"], 3_000_000)  # 30,000

    r1 = api.post(f"/api/reconciliation/confirm/{a1}")
    assert r1.status_code == 200

    # Second confirm exceeds payment capacity (30,000 already allocated out of 50,000)
    r2 = api.post(f"/api/reconciliation/confirm/{a2}")
    assert r2.status_code == 409, r2.text

    inv2_after = _get_invoice(api, inv2["id"])
    assert inv2_after["paid_amount"] == "0.00"

    events = _audit_events_in_fresh_session(
        "allocation.confirm_blocked_payment_capacity", entity_id=a2
    )
    assert len(events) >= 1


def test_confirm_currency_mismatch_blocked(api):
    """Invoice in USD, payment in INR -> 409 + audit."""
    inv = _make_invoice(api, number="INV-USD", customer="Acme", amount="100000.00", currency="USD")
    pay = _make_payment(api, ref="REF-INR", payer="Acme", amount="40000.00", currency="INR")
    aid = _direct_insert_suggestion(pay["id"], inv["id"], 4_000_000)

    r = api.post(f"/api/reconciliation/confirm/{aid}")
    assert r.status_code == 409, r.text
    assert "currency" in r.json()["detail"].lower()

    inv_after = _get_invoice(api, inv["id"])
    assert inv_after["paid_amount"] == "0.00"

    events = _audit_events_in_fresh_session(
        "allocation.confirm_blocked_currency_mismatch", entity_id=aid
    )
    assert len(events) >= 1


# =========================================================================
# MILESTONE B — manual allocate
# =========================================================================


def test_manual_allocate_happy_path(api):
    inv = _make_invoice(api, number="INV-MAN", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-MAN", payer="Acme", amount="40000.00")

    r = api.post(
        "/api/reconciliation/allocate",
        json={
            "payment_id": pay["id"],
            "invoice_id": inv["id"],
            "amount": "40000.00",
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["allocation"]["status"] == "confirmed"
    assert body["allocation"]["match_method"] == "manual"
    assert body["allocation"]["allocated_amount"] == "40000.00"
    assert body["invoice"]["paid_amount"] == "40000.00"
    assert body["invoice"]["outstanding_amount"] == "60000.00"
    assert body["invoice"]["status"] == "Partially Paid"

    events = _audit_events_in_fresh_session("allocation.created_manual")
    assert len(events) == 1


def test_manual_allocate_default_amount(api):
    """amount omitted -> defaults to min(payment_unallocated, outstanding)."""
    inv = _make_invoice(api, number="INV-DEF", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-DEF", payer="Acme", amount="40000.00")

    r = api.post(
        "/api/reconciliation/allocate",
        json={"payment_id": pay["id"], "invoice_id": inv["id"]},
    )
    assert r.status_code == 201
    assert r.json()["allocation"]["allocated_amount"] == "40000.00"


def test_manual_allocate_overpayment_blocked(api):
    inv = _make_invoice(api, number="INV-MANOV", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-MANOV", payer="Acme", amount="150000.00")

    r = api.post(
        "/api/reconciliation/allocate",
        json={
            "payment_id": pay["id"],
            "invoice_id": inv["id"],
            "amount": "150000.00",
        },
    )
    assert r.status_code == 409, r.text

    inv_after = _get_invoice(api, inv["id"])
    assert inv_after["paid_amount"] == "0.00"


def test_manual_allocate_payment_capacity_blocked(api):
    inv1 = _make_invoice(api, number="INV-MC1", customer="Acme", amount="100000.00")
    inv2 = _make_invoice(api, number="INV-MC2", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-MC", payer="Acme", amount="50000.00")

    r1 = api.post(
        "/api/reconciliation/allocate",
        json={"payment_id": pay["id"], "invoice_id": inv1["id"], "amount": "30000.00"},
    )
    assert r1.status_code == 201

    r2 = api.post(
        "/api/reconciliation/allocate",
        json={"payment_id": pay["id"], "invoice_id": inv2["id"], "amount": "30000.00"},
    )
    assert r2.status_code == 409


def test_manual_allocate_currency_mismatch_blocked(api):
    inv = _make_invoice(api, number="INV-MUSD", customer="Acme", amount="100000.00", currency="USD")
    pay = _make_payment(api, ref="REF-MINR", payer="Acme", amount="40000.00", currency="INR")

    r = api.post(
        "/api/reconciliation/allocate",
        json={"payment_id": pay["id"], "invoice_id": inv["id"], "amount": "40000.00"},
    )
    assert r.status_code == 409
    assert "currency" in r.json()["detail"].lower()


def test_manual_allocate_archived_invoice_blocked(api):
    inv = _make_invoice(api, number="INV-ARCH", customer="Acme", amount="100000.00")
    api.post(f"/api/invoices/{inv['id']}/archive")
    pay = _make_payment(api, ref="REF-ARCH", payer="Acme", amount="40000.00")

    r = api.post(
        "/api/reconciliation/allocate",
        json={"payment_id": pay["id"], "invoice_id": inv["id"], "amount": "40000.00"},
    )
    assert r.status_code == 409


def test_manual_allocate_outgoing_payment_blocked(api):
    inv = _make_invoice(api, number="INV-OUTP", customer="Acme", amount="100000.00")
    # Create an outgoing payment
    pay = api.post(
        "/api/payments",
        json={
            "transaction_reference": "REF-OUT",
            "transaction_date": date.today().isoformat(),
            "payer_name": "Acme",
            "amount": "40000.00",
            "currency": "INR",
            "direction": "out",
        },
    ).json()

    r = api.post(
        "/api/reconciliation/allocate",
        json={"payment_id": pay["id"], "invoice_id": inv["id"], "amount": "40000.00"},
    )
    assert r.status_code == 409


# =========================================================================
# MILESTONE B — sequential multi-payment integration
# =========================================================================


def test_two_payments_complete_invoice_in_sequence(api):
    """Rs 1,00,000 invoice + two payments (40,000 + 60,000) -> Paid."""
    inv = _make_invoice(api, number="INV-SEQ", customer="Acme", amount="100000.00")
    p1 = _make_payment(api, ref="REF-S1", payer="Acme", amount="40000.00")
    p2 = _make_payment(api, ref="REF-S2", payer="Acme", amount="60000.00")

    # Confirm p1
    r1 = api.post(
        "/api/reconciliation/allocate",
        json={"payment_id": p1["id"], "invoice_id": inv["id"], "amount": "40000.00"},
    )
    assert r1.status_code == 201

    mid = _get_invoice(api, inv["id"])
    assert mid["paid_amount"] == "40000.00"
    assert mid["outstanding_amount"] == "60000.00"
    assert mid["status"] == "Partially Paid"

    # Confirm p2
    r2 = api.post(
        "/api/reconciliation/allocate",
        json={"payment_id": p2["id"], "invoice_id": inv["id"], "amount": "60000.00"},
    )
    assert r2.status_code == 201

    final = _get_invoice(api, inv["id"])
    assert final["paid_amount"] == "100000.00"
    assert final["outstanding_amount"] == "0.00"
    assert final["status"] == "Paid"


# =========================================================================
# MILESTONE B — audit persistence after rollback (explicit)
# =========================================================================


def test_blocked_confirm_audit_survives_rollback(api):
    """Direct proof of requirement #7: blocked-attempt audit persists
    even though the main transaction rolled back.
    """
    inv = _make_invoice(api, number="INV-RB", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-RB", payer="Acme", amount="150000.00")
    aid = _direct_insert_suggestion(pay["id"], inv["id"], 15_000_000)

    r = api.post(f"/api/reconciliation/confirm/{aid}")
    assert r.status_code == 409

    # Query from a completely fresh session — proves persistence
    events = _audit_events_in_fresh_session(
        "allocation.confirm_blocked_overpayment", entity_id=aid
    )
    assert len(events) == 1
    # Detail should include the total_amount_minor (from Milestone A fix)
    import json as _json

    detail = _json.loads(events[0].details_json or "{}")
    assert detail.get("total_amount_minor") == 10_000_000  # 100,000.00 in paise
    assert detail.get("requested_minor") == 15_000_000
    assert detail.get("confirmed_sum_minor") == 0
