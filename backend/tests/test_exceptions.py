"""Exceptions API tests — Phase 3.5.

All tests use an isolated temporary SQLite database with the same
connect + begin event listeners as Phase 3.4. The live cashflow.db is
NEVER accessed by these tests.
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.main import app

TEST_DB_URL = "sqlite:///./test_cashflow_exceptions.db"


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
        os.remove("test_cashflow_exceptions.db")
    except OSError:
        pass


# ---------- helpers ----------


def _make_invoice(api, *, number="INV-1", customer="Acme", amount="100000.00",
                  po_amount=None, po_number=None, is_draft=False, due_offset_days=30):
    today = date.today()
    body = {
        "invoice_number": number,
        "customer_name": customer,
        "issue_date": today.isoformat(),
        "due_date": (today + timedelta(days=due_offset_days)).isoformat(),
        "total_amount": amount,
        "is_draft": is_draft,
    }
    if po_amount is not None:
        body["purchase_order_amount"] = po_amount
    if po_number is not None:
        body["purchase_order_number"] = po_number
    return api.post("/api/invoices", json=body).json()


def _make_payment(api, *, ref="REF-1", payer="Acme", amount="40000.00",
                  txn_date=None, direction="in"):
    body = {
        "transaction_reference": ref,
        "transaction_date": (txn_date or date.today()).isoformat() if isinstance(txn_date, date) else (txn_date or date.today().isoformat()),
        "payer_name": payer,
        "amount": amount,
        "currency": "INR",
        "direction": direction,
    }
    return api.post("/api/payments", json=body).json()


def _insert_document(invoice_id, document_type, verification_status="verified"):
    from app.models.document import Document

    gen = app.dependency_overrides[get_db]()
    session = next(gen)
    try:
        doc = Document(
            invoice_id=invoice_id,
            document_type=document_type,
            file_path=f"test/{document_type}_{invoice_id}.pdf",
            verification_status=verification_status,
        )
        session.add(doc)
        session.commit()
        return doc.id
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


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


def _insert_duplicate_invoice(number, customer, amount_minor=10_000_000):
    from app.models.invoice import Invoice
    from datetime import date as d

    gen = app.dependency_overrides[get_db]()
    session = next(gen)
    try:
        inv = Invoice(
            invoice_number=number,
            customer_name=customer,
            issue_date=d.today(),
            due_date=d.today() + timedelta(days=30),
            total_amount_minor=amount_minor,
            is_draft=False,
        )
        session.add(inv)
        session.commit()
        return inv.id
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


def _snapshot_counts():
    """Return dict of table row counts (for read-only proof)."""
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
# MISSING DOCUMENT — 5 tests
# =========================================================================


def test_missing_document_detected(api):
    _make_invoice(api, number="INV-MD", customer="Acme")
    r = api.get("/api/exceptions", params={"type": "missing_document"})
    body = r.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["type"] == "missing_document"
    assert item["severity"] == "warning"
    assert item["entity_type"] == "Invoice"
    # Default required types: ["invoice", "delivery_receipt"]
    assert set(item["context"]["missing_types"]) == {"invoice", "delivery_receipt"}


def test_missing_document_partial(api):
    inv = _make_invoice(api, number="INV-MD2", customer="Acme")
    _insert_document(inv["id"], "invoice", "verified")
    r = api.get("/api/exceptions", params={"type": "missing_document"})
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["context"]["missing_types"] == ["delivery_receipt"]


def test_missing_document_all_present_no_exception(api):
    inv = _make_invoice(api, number="INV-MD3", customer="Acme")
    _insert_document(inv["id"], "invoice", "verified")
    _insert_document(inv["id"], "delivery_receipt", "verified")
    r = api.get("/api/exceptions", params={"type": "missing_document"})
    assert r.json()["total"] == 0


def test_missing_document_archived_invoice_skipped(api):
    inv = _make_invoice(api, number="INV-MD4", customer="Acme")
    api.post(f"/api/invoices/{inv['id']}/archive")
    r = api.get("/api/exceptions", params={"type": "missing_document"})
    assert r.json()["total"] == 0


def test_missing_document_rejected_doc_does_not_count(api):
    inv = _make_invoice(api, number="INV-MD5", customer="Acme")
    _insert_document(inv["id"], "invoice", "verified")
    _insert_document(inv["id"], "delivery_receipt", "rejected")  # rejected doesn't count
    r = api.get("/api/exceptions", params={"type": "missing_document"})
    body = r.json()
    assert body["total"] == 1
    assert "delivery_receipt" in body["items"][0]["context"]["missing_types"]


# =========================================================================
# DUPLICATE INVOICE — 3 tests
# =========================================================================


def test_duplicate_invoice_detected(api):
    _make_invoice(api, number="DUP-1", customer="Acme")
    _insert_duplicate_invoice("DUP-1", "Acme")  # direct insert to bypass API prevention
    r = api.get("/api/exceptions", params={"type": "duplicate_invoice"})
    body = r.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["type"] == "duplicate_invoice"
    assert item["context"]["duplicate_count"] == 2
    assert len(item["context"]["duplicate_ids"]) == 2


def test_duplicate_invoice_archived_not_counted(api):
    inv = _make_invoice(api, number="DUP-2", customer="Acme")
    api.post(f"/api/invoices/{inv['id']}/archive")
    _insert_duplicate_invoice("DUP-2", "Acme")
    r = api.get("/api/exceptions", params={"type": "duplicate_invoice"})
    # Only 1 active invoice remains -> no duplicate exception
    assert r.json()["total"] == 0


def test_duplicate_invoice_case_insensitive(api):
    _make_invoice(api, number="DUP-3", customer="Acme")
    _insert_duplicate_invoice("dup-3", "ACME")  # different case
    r = api.get("/api/exceptions", params={"type": "duplicate_invoice"})
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["context"]["duplicate_count"] == 2


# =========================================================================
# PO MISMATCH — 2 tests
# =========================================================================


def test_po_amount_mismatch_detected(api):
    _make_invoice(api, number="INV-PO", customer="Acme",
                  amount="100000.00", po_amount="80000.00", po_number="PO-1")
    r = api.get("/api/exceptions", params={"type": "po_amount_mismatch"})
    body = r.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["context"]["difference"] == "20000.00"
    assert item["context"]["difference_sign"] == "invoice_exceeds_po"


def test_po_amount_matches_no_exception(api):
    _make_invoice(api, number="INV-PO2", customer="Acme",
                  amount="100000.00", po_amount="100000.00", po_number="PO-2")
    r = api.get("/api/exceptions", params={"type": "po_amount_mismatch"})
    assert r.json()["total"] == 0


# =========================================================================
# OVERPAYMENT CANDIDATE — 3 tests
# =========================================================================


def test_overpayment_candidate_detected(api):
    inv = _make_invoice(api, number="INV-OP", customer="Acme", amount="100000.00")
    p1 = _make_payment(api, ref="REF-OP1", payer="Acme", amount="60000.00")
    p2 = _make_payment(api, ref="REF-OP2", payer="Acme", amount="60000.00")
    # Direct-insert two confirmed allocations totaling 120,000 > 100,000
    _insert_allocation(p1["id"], inv["id"], 6_000_000, status="confirmed")
    _insert_allocation(p2["id"], inv["id"], 6_000_000, status="confirmed")

    r = api.get("/api/exceptions", params={"type": "overpayment_candidate"})
    body = r.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["severity"] == "critical"
    assert item["context"]["excess"] == "20000.00"
    assert item["context"]["confirmed_sum"] == "120000.00"


def test_overpayment_no_false_positive_on_partial(api):
    inv = _make_invoice(api, number="INV-OP2", customer="Acme", amount="100000.00")
    p1 = _make_payment(api, ref="REF-OP3", payer="Acme", amount="40000.00")
    _insert_allocation(p1["id"], inv["id"], 4_000_000, status="confirmed")
    r = api.get("/api/exceptions", params={"type": "overpayment_candidate"})
    assert r.json()["total"] == 0


def test_overpayment_ignores_suggested(api):
    inv = _make_invoice(api, number="INV-OP3", customer="Acme", amount="100000.00")
    p1 = _make_payment(api, ref="REF-OP4", payer="Acme", amount="60000.00")
    p2 = _make_payment(api, ref="REF-OP5", payer="Acme", amount="60000.00")
    _insert_allocation(p1["id"], inv["id"], 6_000_000, status="confirmed")
    _insert_allocation(p2["id"], inv["id"], 6_000_000, status="suggested")  # not confirmed
    r = api.get("/api/exceptions", params={"type": "overpayment_candidate"})
    # 60,000 confirmed <= 100,000 total — no overpayment
    assert r.json()["total"] == 0


# =========================================================================
# AMBIGUOUS PAYMENT MATCH — 3 tests
# =========================================================================


def test_ambiguous_payment_match_detected(api):
    inv1 = _make_invoice(api, number="AMB-1", customer="Acme", amount="100000.00")
    inv2 = _make_invoice(api, number="AMB-2", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-AMB", payer="Acme", amount="40000.00")
    _insert_allocation(pay["id"], inv1["id"], 4_000_000, status="suggested")
    _insert_allocation(pay["id"], inv2["id"], 4_000_000, status="suggested")

    r = api.get("/api/exceptions", params={"type": "ambiguous_payment_match"})
    body = r.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["context"]["suggested_count"] == 2
    assert len(item["context"]["suggested_invoice_ids"]) == 2


def test_ambiguous_excluded_when_confirmed_exists(api):
    inv1 = _make_invoice(api, number="AMB-3", customer="Acme", amount="100000.00")
    inv2 = _make_invoice(api, number="AMB-4", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-AMB2", payer="Acme", amount="40000.00")
    _insert_allocation(pay["id"], inv1["id"], 4_000_000, status="confirmed")
    _insert_allocation(pay["id"], inv2["id"], 4_000_000, status="suggested")

    r = api.get("/api/exceptions", params={"type": "ambiguous_payment_match"})
    assert r.json()["total"] == 0  # has a confirmed — not ambiguous


def test_ambiguous_excludes_outgoing(api):
    inv1 = _make_invoice(api, number="AMB-5", customer="Acme", amount="100000.00")
    inv2 = _make_invoice(api, number="AMB-6", customer="Acme", amount="100000.00")
    pay = _make_payment(api, ref="REF-AMB3", payer="Acme", amount="40000.00", direction="out")
    _insert_allocation(pay["id"], inv1["id"], 4_000_000, status="suggested")
    _insert_allocation(pay["id"], inv2["id"], 4_000_000, status="suggested")

    r = api.get("/api/exceptions", params={"type": "ambiguous_payment_match"})
    assert r.json()["total"] == 0  # outgoing payments excluded


# =========================================================================
# UNMATCHED PAYMENT — 4 tests
# =========================================================================


def test_unmatched_payment_today_not_flagged(api):
    _make_payment(api, ref="REF-TODAY", payer="Acme", amount="40000.00",
                  txn_date=date.today())
    r = api.get("/api/exceptions", params={"type": "unmatched_payment"})
    assert r.json()["total"] == 0


def test_unmatched_payment_exactly_7_days_old_flagged(api):
    old_date = date.today() - timedelta(days=7)
    _make_payment(api, ref="REF-OLD7", payer="Acme", amount="40000.00",
                  txn_date=old_date)
    r = api.get("/api/exceptions", params={"type": "unmatched_payment"})
    body = r.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["context"]["age_days"] == 7
    assert item["context"]["threshold_days"] == 7


def test_unmatched_payment_with_confirmed_not_flagged(api):
    inv = _make_invoice(api, number="INV-UNM", customer="Acme", amount="100000.00")
    old_date = date.today() - timedelta(days=30)
    pay = _make_payment(api, ref="REF-OLD30", payer="Acme", amount="40000.00",
                        txn_date=old_date)
    _insert_allocation(pay["id"], inv["id"], 4_000_000, status="confirmed")

    r = api.get("/api/exceptions", params={"type": "unmatched_payment"})
    assert r.json()["total"] == 0  # has a confirmed allocation


def test_unmatched_payment_threshold_zero_disables(api):
    """If threshold_days=0, rule is disabled -> no unmatched exceptions."""
    old_date = date.today() - timedelta(days=30)
    _make_payment(api, ref="REF-OLD30b", payer="Acme", amount="40000.00",
                  txn_date=old_date)
    # Monkeypatch settings.unmatched_payment_threshold_days temporarily
    from app.core import config as cfg
    original = cfg.settings.unmatched_payment_threshold_days
    cfg.settings.unmatched_payment_threshold_days = 0
    try:
        r = api.get("/api/exceptions", params={"type": "unmatched_payment"})
        assert r.json()["total"] == 0
    finally:
        cfg.settings.unmatched_payment_threshold_days = original


# =========================================================================
# FILTERING / PAGINATION / VALIDATION — 5 tests
# =========================================================================


def test_filter_by_type(api):
    inv = _make_invoice(api, number="FILT-1", customer="Acme", amount="100000.00")
    _make_invoice(api, number="FILT-2", customer="Acme",
                  amount="100000.00", po_amount="80000.00")

    r_md = api.get("/api/exceptions", params={"type": "missing_document"})
    r_po = api.get("/api/exceptions", params={"type": "po_amount_mismatch"})
    assert r_md.json()["total"] == 2
    assert r_po.json()["total"] == 1


def test_invalid_type_filter_returns_422(api):
    r = api.get("/api/exceptions", params={"type": "not_a_real_type"})
    assert r.status_code == 422


def test_invalid_severity_filter_returns_422(api):
    r = api.get("/api/exceptions", params={"severity": "extreme"})
    assert r.status_code == 422


def test_invalid_entity_type_filter_returns_422(api):
    r = api.get("/api/exceptions", params={"entity_type": "Customer"})
    assert r.status_code == 422


def test_pagination(api):
    for i in range(3):
        _make_invoice(api, number=f"PAG-{i}", customer="Acme")
    r = api.get("/api/exceptions", params={"type": "missing_document",
                                            "page": 1, "page_size": 2})
    body = r.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2
    assert body["page"] == 1
    assert body["page_size"] == 2


# =========================================================================
# CROSS-CUTTING — 2 tests
# =========================================================================


def test_read_only_no_mutations(api):
    """GET /api/exceptions must not mutate any table."""
    inv = _make_invoice(api, number="RO-1", customer="Acme", amount="100000.00")
    _make_payment(api, ref="REF-RO", payer="Acme", amount="40000.00")

    before = _snapshot_counts()
    api.get("/api/exceptions")
    api.get("/api/exceptions", params={"type": "missing_document"})
    api.get("/api/exceptions", params={"type": "unmatched_payment"})
    after = _snapshot_counts()

    assert before == after, f"Mutations detected: before={before}, after={after}"


def test_sorting_critical_before_warning(api):
    """Overpayment (critical) sorts before missing_document (warning)."""
    inv = _make_invoice(api, number="SORT-1", customer="Acme", amount="100000.00")
    # Trigger overpayment_candidate (critical)
    p1 = _make_payment(api, ref="REF-SORT1", payer="Acme", amount="60000.00")
    p2 = _make_payment(api, ref="REF-SORT2", payer="Acme", amount="60000.00")
    _insert_allocation(p1["id"], inv["id"], 6_000_000, status="confirmed")
    _insert_allocation(p2["id"], inv["id"], 6_000_000, status="confirmed")

    r = api.get("/api/exceptions")
    items = r.json()["items"]
    # First item must be critical (overpayment), then warnings (missing_document)
    assert items[0]["severity"] == "critical"
    severities = [i["severity"] for i in items]
    # critical should come before any warning
    if "warning" in severities:
        first_warning_idx = severities.index("warning")
        assert all(s != "warning" for s in severities[:first_warning_idx])
