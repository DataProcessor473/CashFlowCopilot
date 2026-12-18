"""Dashboard API tests — Phase 5.

All tests use an isolated temporary SQLite database with the same
connect + begin listeners as Phase 3.4. The live cashflow.db is never
accessed.
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app

TEST_DB_URL = "sqlite:///./test_cashflow_dashboard.db"


@pytest.fixture()
def api():
    engine = create_engine(
        TEST_DB_URL,
        connect_args={"check_same_thread": False, "timeout": 5.0},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _test_disable(dbapi_connection, _connection_record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _test_begin(conn):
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
        os.remove("test_cashflow_dashboard.db")
    except OSError:
        pass


# ---------- helpers ----------


def _make_invoice(api, *, number="INV-1", customer="Acme", amount="100000.00",
                  currency="INR", is_draft=False, due_offset_days=30,
                  issue_offset_days=0):
    today = date.today()
    return api.post(
        "/api/invoices",
        json={
            "invoice_number": number,
            "customer_name": customer,
            "issue_date": (today + timedelta(days=issue_offset_days)).isoformat(),
            "due_date": (today + timedelta(days=due_offset_days)).isoformat(),
            "currency": currency,
            "total_amount": amount,
            "is_draft": is_draft,
        },
    ).json()


def _make_payment(api, *, ref="REF-1", payer="Acme", amount="40000.00",
                  currency="INR", txn_date=None, direction="in"):
    today = date.today()
    if txn_date is None:
        txn_date = today
    return api.post(
        "/api/payments",
        json={
            "transaction_reference": ref,
            "transaction_date": txn_date.isoformat() if isinstance(txn_date, date) else txn_date,
            "payer_name": payer,
            "amount": amount,
            "currency": currency,
            "direction": direction,
        },
    ).json()


def _insert_allocation(payment_id, invoice_id, amount_minor, status="confirmed"):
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
            status=status,
        )
        session.add(alloc)
        session.commit()
        return alloc.id
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


def _insert_document(invoice_id, document_type, status="verified"):
    from app.models.document import Document
    gen = app.dependency_overrides[get_db]()
    session = next(gen)
    try:
        doc = Document(
            invoice_id=invoice_id,
            document_type=document_type,
            file_path=f"test/{document_type}_{invoice_id}.pdf",
            verification_status=status,
        )
        session.add(doc)
        session.commit()
        return doc.id
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


def _snapshot_counts():
    from app.models.audit_event import AuditEvent
    from app.models.document import Document
    from app.models.invoice import Invoice
    from app.models.payment_allocation import PaymentAllocation
    from app.models.payment_transaction import PaymentTransaction
    gen = app.dependency_overrides[get_db]()
    session = next(gen)
    try:
        return {
            "invoices": session.query(func.count(Invoice.id)).scalar(),
            "payments": session.query(func.count(PaymentTransaction.id)).scalar(),
            "allocations": session.query(func.count(PaymentAllocation.id)).scalar(),
            "documents": session.query(func.count(Document.id)).scalar(),
            "audit_events": session.query(func.count(AuditEvent.id)).scalar(),
        }
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


# =========================================================================
# EMPTY DATABASE — 1 test
# =========================================================================


def test_empty_dashboard(api):
    r = api.get("/api/dashboard")
    assert r.status_code == 200
    body = r.json()
    assert body["currency"] == "INR"
    assert body["currency_mix"] is None
    assert body["currency_warning"] is None
    assert body["invoices"]["total_count"] == 0
    assert body["invoices"]["total_invoiced"] == "0.00"
    assert body["invoices"]["total_paid"] == "0.00"
    assert body["invoices"]["total_outstanding"] == "0.00"
    assert body["payments"]["incoming_count"] == 0
    assert body["payments"]["outgoing_count"] == 0
    assert body["payments"]["unmatched_incoming"]["count"] == 0
    assert body["payments"]["unmatched_incoming"]["amount"] == "0.00"
    assert body["reconciliation"]["pending_suggestions_count"] == 0
    assert body["exceptions"]["total"] == 0
    assert body["recent_activity"] == []
    assert "generated_at" in body


# =========================================================================
# INVOICE BUCKETS — 6 tests
# =========================================================================


def test_single_paid_invoice(api):
    inv = _make_invoice(api, number="PAID-1", amount="100000.00")
    pay = _make_payment(api, ref="REF-P1", amount="100000.00")
    _insert_allocation(pay["id"], inv["id"], 10_000_000, status="confirmed")

    body = api.get("/api/dashboard").json()
    assert body["invoices"]["total_count"] == 1
    assert body["invoices"]["total_invoiced"] == "100000.00"
    assert body["invoices"]["total_paid"] == "100000.00"
    assert body["invoices"]["total_outstanding"] == "0.00"
    assert body["invoices"]["by_status"]["paid"]["count"] == 1
    assert body["invoices"]["by_status"]["paid"]["amount"] == "100000.00"


def test_single_partially_paid_invoice(api):
    inv = _make_invoice(api, number="PART-1", amount="100000.00")
    pay = _make_payment(api, ref="REF-P2", amount="40000.00")
    _insert_allocation(pay["id"], inv["id"], 4_000_000, status="confirmed")

    body = api.get("/api/dashboard").json()
    assert body["invoices"]["by_status"]["partially_paid"]["count"] == 1
    assert body["invoices"]["by_status"]["partially_paid"]["amount"] == "60000.00"
    assert body["invoices"]["total_outstanding"] == "60000.00"
    assert body["invoices"]["total_paid"] == "40000.00"


def test_single_unpaid_invoice(api):
    _make_invoice(api, number="UNP-1", amount="100000.00")

    body = api.get("/api/dashboard").json()
    assert body["invoices"]["by_status"]["unpaid"]["count"] == 1
    assert body["invoices"]["by_status"]["unpaid"]["amount"] == "100000.00"
    assert body["invoices"]["by_status"]["overdue"]["count"] == 0


def test_single_overdue_unpaid_invoice(api):
    _make_invoice(
        api, number="OVD-1", amount="100000.00",
        issue_offset_days=-60, due_offset_days=-10,
    )

    body = api.get("/api/dashboard").json()
    assert body["invoices"]["by_status"]["overdue"]["count"] == 1
    assert body["invoices"]["by_status"]["overdue"]["amount"] == "100000.00"
    assert body["invoices"]["by_status"]["unpaid"]["count"] == 0


def test_overdue_partially_paid_takes_overdue_precedence(api):
    inv = _make_invoice(
        api, number="OVD-2", amount="100000.00",
        issue_offset_days=-60, due_offset_days=-10,
    )
    pay = _make_payment(api, ref="REF-P3", amount="40000.00")
    _insert_allocation(pay["id"], inv["id"], 4_000_000, status="confirmed")

    body = api.get("/api/dashboard").json()
    assert body["invoices"]["by_status"]["overdue"]["count"] == 1
    assert body["invoices"]["by_status"]["overdue"]["amount"] == "60000.00"
    assert body["invoices"]["by_status"]["partially_paid"]["count"] == 0


def test_multiple_mixed_statuses(api):
    # paid
    inv_paid = _make_invoice(api, number="MIX-PAID", amount="100000.00")
    pay_paid = _make_payment(api, ref="REF-MX1", amount="100000.00")
    _insert_allocation(pay_paid["id"], inv_paid["id"], 10_000_000, status="confirmed")
    # partially paid
    inv_pp = _make_invoice(api, number="MIX-PP", amount="100000.00")
    pay_pp = _make_payment(api, ref="REF-MX2", amount="40000.00")
    _insert_allocation(pay_pp["id"], inv_pp["id"], 4_000_000, status="confirmed")
    # unpaid
    _make_invoice(api, number="MIX-UNP", amount="100000.00")
    # overdue
    _make_invoice(api, number="MIX-OVD", amount="100000.00",
                  issue_offset_days=-60, due_offset_days=-10)

    body = api.get("/api/dashboard").json()
    assert body["invoices"]["total_count"] == 4
    assert body["invoices"]["total_invoiced"] == "400000.00"
    assert body["invoices"]["total_paid"] == "140000.00"
    assert body["invoices"]["by_status"]["paid"]["count"] == 1
    assert body["invoices"]["by_status"]["partially_paid"]["count"] == 1
    assert body["invoices"]["by_status"]["unpaid"]["count"] == 1
    assert body["invoices"]["by_status"]["overdue"]["count"] == 1


# =========================================================================
# ARCHIVED / DRAFT — 4 tests
# =========================================================================


def test_archived_invoice_excluded(api):
    inv = _make_invoice(api, number="ARCH-1", amount="100000.00")
    api.post(f"/api/invoices/{inv['id']}/archive")

    body = api.get("/api/dashboard").json()
    assert body["invoices"]["total_count"] == 0
    assert body["invoices"]["total_invoiced"] == "0.00"


def test_draft_invoice_not_in_totals_shown_in_bucket(api):
    _make_invoice(api, number="DRAFT-1", amount="100000.00", is_draft=True)

    body = api.get("/api/dashboard").json()
    assert body["invoices"]["total_count"] == 0
    assert body["invoices"]["total_invoiced"] == "0.00"
    assert body["invoices"]["by_status"]["draft"]["count"] == 1
    assert body["invoices"]["by_status"]["draft"]["amount"] == "100000.00"


def test_archived_draft_excluded_everywhere(api):
    inv = _make_invoice(api, number="DRAFT-2", amount="100000.00", is_draft=True)
    api.post(f"/api/invoices/{inv['id']}/archive")

    body = api.get("/api/dashboard").json()
    assert body["invoices"]["total_count"] == 0
    assert body["invoices"]["by_status"]["draft"]["count"] == 0


def test_archived_invoice_with_confirmed_allocation(api):
    """Archived invoice's confirmed allocations must NOT inflate totals."""
    inv = _make_invoice(api, number="ARCH-CONF", amount="100000.00")
    pay = _make_payment(api, ref="REF-AC", amount="40000.00")
    _insert_allocation(pay["id"], inv["id"], 4_000_000, status="confirmed")
    api.post(f"/api/invoices/{inv['id']}/archive")

    body = api.get("/api/dashboard").json()
    # Archived invoice excluded from total_paid / total_invoiced
    assert body["invoices"]["total_count"] == 0
    assert body["invoices"]["total_paid"] == "0.00"
    assert body["invoices"]["total_invoiced"] == "0.00"
    assert body["payments"]["total_received"] == "0.00"
    # The payment still has a confirmed allocation → not counted as unmatched
    assert body["payments"]["unmatched_incoming"]["count"] == 0


def test_draft_invoice_with_confirmed_allocation(api):
    """Draft invoice's confirmed allocations must NOT inflate totals."""
    inv = _make_invoice(api, number="DRAFT-CONF", amount="100000.00", is_draft=True)
    pay = _make_payment(api, ref="REF-DC", amount="40000.00")
    _insert_allocation(pay["id"], inv["id"], 4_000_000, status="confirmed")

    body = api.get("/api/dashboard").json()
    assert body["invoices"]["total_count"] == 0
    assert body["invoices"]["total_paid"] == "0.00"
    assert body["payments"]["total_received"] == "0.00"
    assert body["invoices"]["by_status"]["draft"]["count"] == 1
    # Payment has a confirmed allocation → not unmatched
    assert body["payments"]["unmatched_incoming"]["count"] == 0


# =========================================================================
# ALLOCATION ACCOUNTING — 3 tests
# =========================================================================


def test_confirmed_allocations_counted(api):
    inv = _make_invoice(api, number="CONF-1", amount="100000.00")
    pay = _make_payment(api, ref="REF-C1", amount="40000.00")
    _insert_allocation(pay["id"], inv["id"], 4_000_000, status="confirmed")

    body = api.get("/api/dashboard").json()
    assert body["invoices"]["total_paid"] == "40000.00"
    assert body["payments"]["total_received"] == "40000.00"


def test_suggested_ignored_in_balances(api):
    inv = _make_invoice(api, number="SUG-1", amount="100000.00")
    pay = _make_payment(api, ref="REF-S1", amount="40000.00")
    _insert_allocation(pay["id"], inv["id"], 4_000_000, status="suggested")

    body = api.get("/api/dashboard").json()
    assert body["invoices"]["total_paid"] == "0.00"
    assert body["invoices"]["total_outstanding"] == "100000.00"
    assert body["reconciliation"]["pending_suggestions_count"] == 1


def test_rejected_ignored_in_balances(api):
    inv = _make_invoice(api, number="REJ-1", amount="100000.00")
    pay = _make_payment(api, ref="REF-R1", amount="40000.00")
    _insert_allocation(pay["id"], inv["id"], 4_000_000, status="rejected")

    body = api.get("/api/dashboard").json()
    assert body["invoices"]["total_paid"] == "0.00"
    assert body["invoices"]["total_outstanding"] == "100000.00"


# =========================================================================
# PAYMENTS SECTION — 4 tests
# =========================================================================


def test_incoming_and_outgoing_counts(api):
    _make_payment(api, ref="IN-1", amount="10000.00", direction="in")
    _make_payment(api, ref="IN-2", amount="20000.00", direction="in")
    _make_payment(api, ref="OUT-1", amount="5000.00", direction="out")

    body = api.get("/api/dashboard").json()
    assert body["payments"]["incoming_count"] == 2
    assert body["payments"]["outgoing_count"] == 1


def test_unmatched_incoming_no_confirmed(api):
    _make_payment(api, ref="UNM-1", amount="40000.00", direction="in")

    body = api.get("/api/dashboard").json()
    assert body["payments"]["unmatched_incoming"]["count"] == 1
    assert body["payments"]["unmatched_incoming"]["amount"] == "40000.00"


def test_unmatched_incoming_excludes_confirmed(api):
    inv = _make_invoice(api, number="UM-EX", amount="100000.00")
    pay = _make_payment(api, ref="UNM-CONF", amount="40000.00")
    _insert_allocation(pay["id"], inv["id"], 4_000_000, status="confirmed")

    body = api.get("/api/dashboard").json()
    assert body["payments"]["unmatched_incoming"]["count"] == 0
    assert body["payments"]["unmatched_incoming"]["amount"] == "0.00"


def test_unmatched_incoming_with_suggested_still_counts(api):
    """Suggested-only payment is still unmatched on dashboard."""
    inv = _make_invoice(api, number="UM-SUG", amount="100000.00")
    pay = _make_payment(api, ref="UNM-SUG-1", amount="40000.00")
    _insert_allocation(pay["id"], inv["id"], 4_000_000, status="suggested")

    body = api.get("/api/dashboard").json()
    assert body["payments"]["unmatched_incoming"]["count"] == 1
    assert body["payments"]["unmatched_incoming"]["amount"] == "40000.00"


def test_payment_partially_allocated_not_unmatched(api):
    """Payment with 1 confirmed partial allocation is NOT unmatched."""
    inv = _make_invoice(api, number="UM-PART", amount="100000.00")
    pay = _make_payment(api, ref="UNM-PART-1", amount="40000.00")
    # Confirm only 20,000 of the 40,000 payment
    _insert_allocation(pay["id"], inv["id"], 2_000_000, status="confirmed")

    body = api.get("/api/dashboard").json()
    assert body["payments"]["unmatched_incoming"]["count"] == 0


# =========================================================================
# RECONCILIATION — 1 test
# =========================================================================


def test_pending_suggestions_count(api):
    inv = _make_invoice(api, number="RCN-1", amount="100000.00")
    p1 = _make_payment(api, ref="RCN-P1", amount="30000.00")
    p2 = _make_payment(api, ref="RCN-P2", amount="30000.00")
    p3 = _make_payment(api, ref="RCN-P3", amount="30000.00")
    _insert_allocation(p1["id"], inv["id"], 3_000_000, status="suggested")
    _insert_allocation(p2["id"], inv["id"], 3_000_000, status="suggested")
    _insert_allocation(p3["id"], inv["id"], 3_000_000, status="confirmed")

    body = api.get("/api/dashboard").json()
    assert body["reconciliation"]["pending_suggestions_count"] == 2


# =========================================================================
# EXCEPTIONS — 2 tests
# =========================================================================


def test_exceptions_aggregated(api):
    # 2 missing_document + 1 po_amount_mismatch + 1 overpayment_candidate
    _make_invoice(api, number="EX-MD1", amount="100000.00")
    _make_invoice(api, number="EX-MD2", amount="100000.00")
    _make_invoice(api, number="EX-PO", amount="100000.00",
                  )  # will set PO amount via direct DB? Need another path
    # For PO mismatch, use PATCH to add purchase_order_amount
    inv_po_list = api.get("/api/invoices", params={"customer": "Acme"}).json()
    # Find EX-PO
    po_inv = next((i for i in inv_po_list["items"] if i["invoice_number"] == "EX-PO"), None)
    if po_inv:
        api.patch(f"/api/invoices/{po_inv['id']}", json={"purchase_order_amount": "80000.00"})

    # Overpayment: direct-insert confirmed allocations > total
    inv_ov = _make_invoice(api, number="EX-OV", amount="100000.00")
    p1 = _make_payment(api, ref="EX-OV-1", amount="60000.00")
    p2 = _make_payment(api, ref="EX-OV-2", amount="60000.00")
    _insert_allocation(p1["id"], inv_ov["id"], 6_000_000, status="confirmed")
    _insert_allocation(p2["id"], inv_ov["id"], 6_000_000, status="confirmed")

    body = api.get("/api/dashboard").json()
    assert body["exceptions"]["by_type"]["missing_document"] == 4  # 4 invoices w/o docs
    assert body["exceptions"]["by_type"]["overpayment_candidate"] == 1
    assert body["exceptions"]["by_type"]["po_amount_mismatch"] >= 1
    assert body["exceptions"]["by_severity"]["critical"] == 1
    assert body["exceptions"]["by_severity"]["warning"] >= 5


def test_exceptions_empty(api):
    body = api.get("/api/dashboard").json()
    assert body["exceptions"]["total"] == 0
    assert body["exceptions"]["by_severity"]["critical"] == 0
    assert body["exceptions"]["by_severity"]["warning"] == 0


# =========================================================================
# RECENT ACTIVITY — 2 tests
# =========================================================================


def test_recent_activity_default(api):
    _make_invoice(api, number="ACT-1")
    _make_payment(api, ref="ACT-P1", amount="10000.00")

    body = api.get("/api/dashboard").json()
    assert len(body["recent_activity"]) >= 2
    actions = {a["action"] for a in body["recent_activity"]}
    assert "invoice.created" in actions
    assert "payment.created" in actions
    # Summaries are non-empty strings
    for item in body["recent_activity"]:
        assert item["summary"]


def test_recent_activity_limit_and_include_flag(api):
    for i in range(5):
        _make_invoice(api, number=f"ACT-L{i}")

    body2 = api.get("/api/dashboard", params={"recent_limit": 2}).json()
    assert len(body2["recent_activity"]) == 2

    body_no = api.get("/api/dashboard", params={"include_activity": "false"}).json()
    assert body_no["recent_activity"] == []


# =========================================================================
# CURRENCY — 2 tests
# =========================================================================


def test_single_currency_no_warning(api):
    _make_invoice(api, number="CCY-1", amount="100000.00", currency="INR")

    body = api.get("/api/dashboard").json()
    assert body["currency"] == "INR"
    assert body["currency_mix"] is None
    assert body["currency_warning"] is None
    assert body["invoices"]["total_invoiced"] == "100000.00"


def test_mixed_currency_nulls_monetary_fields(api):
    _make_invoice(api, number="CCY-MIX1", amount="100000.00", currency="INR")
    _make_invoice(api, number="CCY-MIX2", amount="50000.00", currency="USD")

    body = api.get("/api/dashboard").json()
    assert body["currency"] == "MIXED"
    assert set(body["currency_mix"]) == {"INR", "USD"}
    assert body["currency_warning"] is not None
    # Monetary fields null
    assert body["invoices"]["total_invoiced"] is None
    assert body["invoices"]["total_paid"] is None
    assert body["invoices"]["total_outstanding"] is None
    assert body["payments"]["total_received"] is None
    assert body["payments"]["unmatched_incoming"]["amount"] is None
    # Counts still valid
    assert body["invoices"]["total_count"] == 2


# =========================================================================
# PAGINATION / VALIDATION — 2 tests
# =========================================================================


def test_negative_recent_limit_422(api):
    r = api.get("/api/dashboard", params={"recent_limit": -1})
    assert r.status_code == 422


def test_recent_limit_above_50_clamped(api):
    for i in range(60):
        _make_invoice(api, number=f"CLAMP-{i}")
    body = api.get("/api/dashboard", params={"recent_limit": 100}).json()
    assert len(body["recent_activity"]) == 50  # clamped


# =========================================================================
# READ-ONLY — 1 test
# =========================================================================


def test_read_only_no_mutations(api):
    _make_invoice(api, number="RO-1", amount="100000.00")
    _make_payment(api, ref="RO-P1", amount="40000.00")

    before = _snapshot_counts()
    api.get("/api/dashboard")
    api.get("/api/dashboard", params={"recent_limit": 0, "include_activity": "false"})
    after = _snapshot_counts()

    assert before == after, f"Mutations: before={before}, after={after}"


# =========================================================================
# NO DOUBLE COUNTING — 1 test
# =========================================================================


def test_payment_to_two_invoices_no_double_count(api):
    inv1 = _make_invoice(api, number="DC-1", amount="100000.00")
    inv2 = _make_invoice(api, number="DC-2", amount="100000.00")
    pay = _make_payment(api, ref="DC-P1", amount="60000.00")
    _insert_allocation(pay["id"], inv1["id"], 3_000_000, status="confirmed")
    _insert_allocation(pay["id"], inv2["id"], 3_000_000, status="confirmed")

    body = api.get("/api/dashboard").json()
    # Payment amount is 60,000, split across two confirmed allocations
    assert body["invoices"]["total_paid"] == "60000.00"
    assert body["payments"]["total_received"] == "60000.00"
    assert body["payments"]["unmatched_incoming"]["count"] == 0
