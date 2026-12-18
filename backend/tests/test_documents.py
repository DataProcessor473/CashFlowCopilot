"""Documents API tests — Phase 4.

All tests use:
  - isolated temporary SQLite database (tmp_path / test.db)
  - isolated temporary upload directory (tmp_path / uploads)
  - same connect + begin listeners as Phase 3.4/3.5
The live cashflow.db and data/uploads directory are NEVER touched.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func
from sqlalchemy.orm import Session, sessionmaker

from app.core import config as cfg
from app.core.database import Base, get_db
from app.main import app

# Minimal valid file contents
PDF_BYTES = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f"
    b"\x00\x01\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)
JPG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
TXT_BYTES = b"this is plain text"


# -------------------------------------------------------------------------
# Fixture
# -------------------------------------------------------------------------


@pytest.fixture()
def api(tmp_path):
    test_db_path = tmp_path / "test_docs.db"
    test_db_url = f"sqlite:///{test_db_path}"
    engine = create_engine(
        test_db_url,
        connect_args={"check_same_thread": False, "timeout": 5.0},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _dis(dbapi_connection, _connection_record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _beg(conn):
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    Base.metadata.drop_all(bind=engine)
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, class_=Session
    )

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    # Isolated upload directory — monkeypatch settings.upload_dir
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    original_upload_dir = cfg.settings.upload_dir
    cfg.settings.upload_dir = str(upload_dir)

    app.dependency_overrides[get_db] = override_get_db
    try:
        # Use raise_server_exceptions=False so tests that deliberately cause
        # a 500 (via monkeypatching failures in cleanup tests) can inspect
        # the HTTP response instead of receiving the propagated exception.
        # In production, uvicorn returns the 500 response directly — this
        # TestClient setting makes the test harness match production.
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        cfg.settings.upload_dir = original_upload_dir
        engine.dispose()


def _upload(api, *, filename, content, document_type, invoice_id=None):
    files = {"file": (filename, content)}
    data = {"document_type": document_type}
    if invoice_id is not None:
        data["invoice_id"] = str(invoice_id)
    return api.post("/api/documents", files=files, data=data)


def _make_invoice(api, *, number="INV-D1", customer="Acme", amount="100000.00"):
    today = date.today()
    return api.post(
        "/api/invoices",
        json={
            "invoice_number": number,
            "customer_name": customer,
            "issue_date": today.isoformat(),
            "due_date": (today.isoformat()),
            "total_amount": amount,
        },
    ).json()


def _db_session():
    gen = app.dependency_overrides[get_db]()
    return gen, next(gen)


def _audit_events(action: str, entity_id: int | None = None):
    from app.models.audit_event import AuditEvent
    gen, session = _db_session()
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


def _doc_row(doc_id: int):
    from app.models.document import Document
    gen, session = _db_session()
    try:
        return session.get(Document, doc_id)
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


# =========================================================================
# UPLOAD HAPPY PATHS — 5 tests
# =========================================================================


def test_upload_pdf(api):
    r = _upload(api, filename="doc.pdf", content=PDF_BYTES, document_type="invoice")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["document_type"] == "invoice"
    assert body["verification_status"] == "pending"
    assert body["extraction_status"] == "unavailable_pdf"
    assert body["original_filename"] == "doc.pdf"
    # File exists on disk
    assert (cfg.settings.upload_path / body["file_path"]).exists()


def test_upload_png(api):
    r = _upload(api, filename="scan.png", content=PNG_BYTES, document_type="invoice")
    assert r.status_code == 201, r.text
    assert r.json()["extraction_status"] == "unavailable"  # no Tesseract in env


def test_upload_jpg(api):
    r = _upload(api, filename="photo.jpg", content=JPG_BYTES, document_type="invoice")
    assert r.status_code == 201, r.text


def test_upload_jpeg_extension(api):
    r = _upload(api, filename="photo.jpeg", content=JPG_BYTES, document_type="invoice")
    assert r.status_code == 201, r.text


def test_upload_with_invoice_attachment(api):
    inv = _make_invoice(api)
    r = _upload(
        api,
        filename="doc.pdf",
        content=PDF_BYTES,
        document_type="invoice",
        invoice_id=inv["id"],
    )
    assert r.status_code == 201, r.text
    assert r.json()["invoice_id"] == inv["id"]


# =========================================================================
# UPLOAD VALIDATION — 7 tests
# =========================================================================


def test_upload_invalid_extension_415(api):
    before_files = list(cfg.settings.upload_path.iterdir())
    r = _upload(api, filename="notes.txt", content=TXT_BYTES, document_type="invoice")
    assert r.status_code == 415, r.text
    assert list(cfg.settings.upload_path.iterdir()) == before_files  # no file written


def test_upload_extension_case_insensitive(api):
    r = _upload(api, filename="DOC.PDF", content=PDF_BYTES, document_type="invoice")
    assert r.status_code == 201, r.text


def test_upload_invalid_document_type_422(api):
    r = _upload(api, filename="doc.pdf", content=PDF_BYTES, document_type="unknown")
    assert r.status_code == 422, r.text


def test_upload_invalid_invoice_id_422(api):
    before_files = list(cfg.settings.upload_path.iterdir())
    r = _upload(
        api,
        filename="doc.pdf",
        content=PDF_BYTES,
        document_type="invoice",
        invoice_id=99999,
    )
    assert r.status_code == 422, r.text
    assert list(cfg.settings.upload_path.iterdir()) == before_files  # no file written


def test_upload_magic_byte_mismatch_415(api):
    before_files = list(cfg.settings.upload_path.iterdir())
    r = _upload(api, filename="fake.pdf", content=PNG_BYTES, document_type="invoice")
    assert r.status_code == 415, r.text
    assert list(cfg.settings.upload_path.iterdir()) == before_files  # no file written


def test_upload_oversize_413(api):
    # Temporarily shrink the limit
    original_limit = cfg.settings.max_document_size_bytes
    cfg.settings.max_document_size_bytes = 500
    try:
        big = PDF_BYTES + b"x" * 2000
        r = _upload(api, filename="big.pdf", content=big, document_type="invoice")
        assert r.status_code == 413, r.text
    finally:
        cfg.settings.max_document_size_bytes = original_limit


def test_upload_empty_file_415(api):
    before_files = list(cfg.settings.upload_path.iterdir())
    r = _upload(api, filename="empty.pdf", content=b"", document_type="invoice")
    assert r.status_code == 415, r.text
    assert list(cfg.settings.upload_path.iterdir()) == before_files


# =========================================================================
# UPLOAD FILE SAFETY — 2 tests
# =========================================================================


def test_upload_original_filename_sanitized(api):
    r = _upload(
        api,
        filename="../../etc/passwd.pdf",
        content=PDF_BYTES,
        document_type="invoice",
    )
    assert r.status_code == 201, r.text
    body = r.json()
    # file_path is UUID-based — no traversal
    assert ".." not in body["file_path"]
    assert "/" not in body["file_path"]
    # original_filename stored as basename only
    assert body["original_filename"] == "passwd.pdf"


def test_upload_distinct_paths_no_overwrite(api):
    r1 = _upload(api, filename="a.pdf", content=PDF_BYTES, document_type="invoice")
    r2 = _upload(api, filename="b.pdf", content=PDF_BYTES, document_type="invoice")
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["file_path"] != r2.json()["file_path"]
    assert (cfg.settings.upload_path / r1.json()["file_path"]).exists()
    assert (cfg.settings.upload_path / r2.json()["file_path"]).exists()


# =========================================================================
# CLEANUP ON FAILURE — 3 tests
# =========================================================================


def test_upload_db_failure_cleans_up_file(api, monkeypatch):
    from app.repositories import document_repo as doc_repo

    def boom(*args, **kwargs):
        raise RuntimeError("simulated DB failure")

    monkeypatch.setattr(doc_repo, "create", boom)

    before_files = set(p.name for p in cfg.settings.upload_path.iterdir())
    r = _upload(api, filename="doc.pdf", content=PDF_BYTES, document_type="invoice")
    assert r.status_code == 500, r.text
    after_files = set(p.name for p in cfg.settings.upload_path.iterdir())
    assert after_files == before_files  # no orphan file


def test_upload_audit_failure_cleans_up_file_and_rolls_back_db(api, monkeypatch):
    from app.services import audit_service as audit_svc

    def boom(*args, **kwargs):
        raise RuntimeError("simulated audit failure")

    monkeypatch.setattr(audit_svc, "record", boom)

    before_files = set(p.name for p in cfg.settings.upload_path.iterdir())
    r = _upload(api, filename="doc.pdf", content=PDF_BYTES, document_type="invoice")
    assert r.status_code == 500
    after_files = set(p.name for p in cfg.settings.upload_path.iterdir())
    assert after_files == before_files  # file cleaned up
    # No document row created (rollback succeeded)
    from app.models.document import Document
    gen, session = _db_session()
    try:
        assert session.query(func.count(Document.id)).scalar() == 0
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


def test_upload_cleanup_only_runs_pre_commit(api, monkeypatch):
    """If commit succeeds but a later operation raises, the file MUST NOT be deleted."""
    from sqlalchemy.orm import Session as SaSession

    original_refresh = SaSession.refresh

    call_count = {"n": 0}

    def boom_refresh(self, *args, **kwargs):
        call_count["n"] += 1
        raise RuntimeError("simulated post-commit refresh failure")

    monkeypatch.setattr(SaSession, "refresh", boom_refresh)

    try:
        r = _upload(api, filename="doc.pdf", content=PDF_BYTES, document_type="invoice")
        assert r.status_code == 500
        # File MUST still exist — commit succeeded, refresh failed after
        files = list(cfg.settings.upload_path.iterdir())
        assert len(files) >= 1
        # DB row MUST exist
        from app.models.document import Document
        gen, session = _db_session()
        try:
            assert session.query(func.count(Document.id)).scalar() >= 1
        finally:
            try:
                next(gen)
            except StopIteration:
                pass
    finally:
        monkeypatch.setattr(SaSession, "refresh", original_refresh)


# =========================================================================
# LIST / DETAIL — 3 tests
# =========================================================================


def test_list_documents(api):
    for i in range(3):
        _upload(api, filename=f"d{i}.pdf", content=PDF_BYTES, document_type="invoice")
    r = api.get("/api/documents")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 3
    assert len(body["items"]) == 3
    # extraction_data null in list
    assert all(item["extraction_data"] is None for item in body["items"])


def test_list_documents_filters(api):
    inv = _make_invoice(api)
    _upload(api, filename="a.pdf", content=PDF_BYTES, document_type="invoice",
            invoice_id=inv["id"])
    _upload(api, filename="b.pdf", content=PDF_BYTES, document_type="delivery_receipt",
            invoice_id=inv["id"])
    _upload(api, filename="c.pdf", content=PDF_BYTES, document_type="invoice")

    # Filter by invoice_id
    r = api.get("/api/documents", params={"invoice_id": inv["id"]})
    assert r.json()["total"] == 2

    # Filter by document_type
    r = api.get("/api/documents", params={"document_type": "invoice"})
    assert r.json()["total"] == 2

    # Filter by verification_status
    r = api.get("/api/documents", params={"verification_status": "pending"})
    assert r.json()["total"] == 3

    # Invalid document_type → 422
    r = api.get("/api/documents", params={"document_type": "nope"})
    assert r.status_code == 422


def test_get_document_detail_includes_extraction_data(api):
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="invoice")
    doc_id = r.json()["id"]
    detail = api.get(f"/api/documents/{doc_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["extraction_data"] is not None
    assert body["extraction_data"]["status"] == "unavailable_pdf"


# =========================================================================
# UPDATE / VERIFY — 5 tests
# =========================================================================


def test_patch_verification_status(api):
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="invoice")
    doc_id = r.json()["id"]
    r2 = api.patch(f"/api/documents/{doc_id}", json={"verification_status": "verified"})
    assert r2.status_code == 200
    assert r2.json()["verification_status"] == "verified"
    events = _audit_events("document.updated", entity_id=doc_id)
    assert len(events) == 1
    import json
    detail = json.loads(events[0].details_json)
    assert detail["verification_status_old"] == "pending"
    assert detail["verification_status_new"] == "verified"
    assert detail["changed_fields"] == ["verification_status"]


def test_patch_invoice_attachment(api):
    inv = _make_invoice(api)
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="invoice")
    doc_id = r.json()["id"]
    r2 = api.patch(f"/api/documents/{doc_id}", json={"invoice_id": inv["id"]})
    assert r2.status_code == 200
    assert r2.json()["invoice_id"] == inv["id"]
    events = _audit_events("document.updated", entity_id=doc_id)
    import json
    detail = json.loads(events[0].details_json)
    assert detail["invoice_id_old"] is None
    assert detail["invoice_id_new"] == inv["id"]
    assert detail["changed_fields"] == ["invoice_id"]


def test_patch_invoice_id_null_detaches(api):
    inv = _make_invoice(api)
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="invoice",
                invoice_id=inv["id"])
    doc_id = r.json()["id"]
    r2 = api.patch(f"/api/documents/{doc_id}", json={"invoice_id": None})
    assert r2.status_code == 200
    assert r2.json()["invoice_id"] is None
    events = _audit_events("document.updated", entity_id=doc_id)
    import json
    detail = json.loads(events[0].details_json)
    assert detail["invoice_id_old"] == inv["id"]
    assert detail["invoice_id_new"] is None


def test_patch_document_type(api):
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="other")
    doc_id = r.json()["id"]
    r2 = api.patch(f"/api/documents/{doc_id}", json={"document_type": "delivery_receipt"})
    assert r2.status_code == 200
    assert r2.json()["document_type"] == "delivery_receipt"
    events = _audit_events("document.updated", entity_id=doc_id)
    import json
    detail = json.loads(events[0].details_json)
    assert detail["document_type_old"] == "other"
    assert detail["document_type_new"] == "delivery_receipt"


def test_patch_invalid_values_422(api):
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="invoice")
    doc_id = r.json()["id"]

    r2 = api.patch(f"/api/documents/{doc_id}", json={"verification_status": "invalid"})
    assert r2.status_code == 422
    r3 = api.patch(f"/api/documents/{doc_id}", json={"document_type": "nope"})
    assert r3.status_code == 422
    r4 = api.patch(f"/api/documents/{doc_id}", json={"invoice_id": 99999})
    assert r4.status_code == 422

    # Empty PATCH → 200 no-op
    r5 = api.patch(f"/api/documents/{doc_id}", json={})
    assert r5.status_code == 200
    # No audit event for empty PATCH
    events = _audit_events("document.updated", entity_id=doc_id)
    assert len(events) == 0


# =========================================================================
# PATCH EXPLICIT NULL VALIDATION — 2 tests
# =========================================================================


def test_patch_document_type_explicit_null_422(api):
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="invoice")
    doc_id = r.json()["id"]
    r2 = api.patch(f"/api/documents/{doc_id}", json={"document_type": None})
    assert r2.status_code == 422, r2.text
    # Document unchanged
    doc = api.get(f"/api/documents/{doc_id}").json()
    assert doc["document_type"] == "invoice"
    # No audit event
    events = _audit_events("document.updated", entity_id=doc_id)
    assert len(events) == 0


def test_patch_verification_status_explicit_null_422(api):
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="invoice")
    doc_id = r.json()["id"]
    r2 = api.patch(f"/api/documents/{doc_id}", json={"verification_status": None})
    assert r2.status_code == 422, r2.text
    doc = api.get(f"/api/documents/{doc_id}").json()
    assert doc["verification_status"] == "pending"
    events = _audit_events("document.updated", entity_id=doc_id)
    assert len(events) == 0


# =========================================================================
# VERIFICATION TRANSITION AUDITING — 2 tests
# =========================================================================


def test_verification_transition_pending_to_rejected_audits_old_new(api):
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="invoice")
    doc_id = r.json()["id"]
    api.patch(f"/api/documents/{doc_id}", json={"verification_status": "rejected"})
    events = _audit_events("document.updated", entity_id=doc_id)
    assert len(events) == 1
    import json
    detail = json.loads(events[0].details_json)
    assert detail["verification_status_old"] == "pending"
    assert detail["verification_status_new"] == "rejected"


def test_verification_no_change_no_audit(api):
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="invoice")
    doc_id = r.json()["id"]
    r2 = api.patch(f"/api/documents/{doc_id}", json={"verification_status": "pending"})
    assert r2.status_code == 200
    events = _audit_events("document.updated", entity_id=doc_id)
    assert len(events) == 0


# =========================================================================
# PATCH MULTI-FIELD AUDIT — 1 test
# =========================================================================


def test_patch_multiple_fields_audit_includes_all_old_new(api):
    inv = _make_invoice(api)
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="other")
    doc_id = r.json()["id"]
    r2 = api.patch(
        f"/api/documents/{doc_id}",
        json={"invoice_id": inv["id"], "verification_status": "verified",
              "document_type": "invoice"},
    )
    assert r2.status_code == 200
    events = _audit_events("document.updated", entity_id=doc_id)
    assert len(events) == 1
    import json
    detail = json.loads(events[0].details_json)
    assert detail["invoice_id_old"] is None
    assert detail["invoice_id_new"] == inv["id"]
    assert detail["document_type_old"] == "other"
    assert detail["document_type_new"] == "invoice"
    assert detail["verification_status_old"] == "pending"
    assert detail["verification_status_new"] == "verified"
    assert set(detail["changed_fields"]) == {"invoice_id", "document_type", "verification_status"}


# =========================================================================
# FILE DOWNLOAD — 3 tests
# =========================================================================


def test_download_file_returns_exact_bytes(api):
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="invoice")
    doc_id = r.json()["id"]
    d = api.get(f"/api/documents/{doc_id}/file")
    assert d.status_code == 200
    assert d.content == PDF_BYTES
    assert "application/pdf" in d.headers["content-type"]
    assert "inline" in d.headers["content-disposition"]


def test_download_missing_file_404(api):
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="invoice")
    doc_id = r.json()["id"]
    body = r.json()
    # Remove file from disk
    (cfg.settings.upload_path / body["file_path"]).unlink()
    d = api.get(f"/api/documents/{doc_id}/file")
    assert d.status_code == 404


def test_download_traversal_attempt_404(api):
    """Tamper file_path in DB to escape upload dir → 404."""
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="invoice")
    doc_id = r.json()["id"]
    # Tamper DB
    from app.models.document import Document
    gen, session = _db_session()
    try:
        doc = session.get(Document, doc_id)
        doc.file_path = "../../etc/passwd"
        session.commit()
    finally:
        try:
            next(gen)
        except StopIteration:
            pass
    d = api.get(f"/api/documents/{doc_id}/file")
    assert d.status_code == 404


# =========================================================================
# SYMLINK PROTECTION — 1 test
# =========================================================================


def test_download_symlink_rejected_404(api, tmp_path):
    """If the stored file_path resolves to a symlink, download returns 404."""
    r = _upload(api, filename="d.pdf", content=PDF_BYTES, document_type="invoice")
    doc_id = r.json()["id"]
    body = r.json()
    original_file = cfg.settings.upload_path / body["file_path"]
    # Replace with a symlink to a real file outside uploads
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(PDF_BYTES)
    original_file.unlink()
    try:
        original_file.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not supported on this platform")

    d = api.get(f"/api/documents/{doc_id}/file")
    assert d.status_code == 404


# =========================================================================
# EXCEPTION INTEGRATION — 3 tests
# =========================================================================


def test_upload_resolves_missing_document_exception(api):
    inv = _make_invoice(api)
    # Initially, invoice has missing documents
    exc_before = api.get("/api/exceptions", params={"type": "missing_document"}).json()
    assert exc_before["total"] == 1
    # Upload both required document types
    _upload(api, filename="dr.pdf", content=PDF_BYTES, document_type="delivery_receipt",
            invoice_id=inv["id"])
    _upload(api, filename="inv.pdf", content=PDF_BYTES, document_type="invoice",
            invoice_id=inv["id"])
    exc_after = api.get("/api/exceptions", params={"type": "missing_document"}).json()
    assert exc_after["total"] == 0


def test_pending_status_still_counts_as_present(api):
    """Pending (unverified) documents count as present — existing Phase 3.5 behavior."""
    inv = _make_invoice(api)
    # Upload pending documents
    _upload(api, filename="dr.pdf", content=PDF_BYTES, document_type="delivery_receipt",
            invoice_id=inv["id"])
    _upload(api, filename="inv.pdf", content=PDF_BYTES, document_type="invoice",
            invoice_id=inv["id"])
    # Exception should resolve even though documents are pending
    exc = api.get("/api/exceptions", params={"type": "missing_document"}).json()
    assert exc["total"] == 0


def test_rejected_document_re_surfaces_exception(api):
    inv = _make_invoice(api)
    r = _upload(api, filename="dr.pdf", content=PDF_BYTES, document_type="delivery_receipt",
                invoice_id=inv["id"])
    doc_id = r.json()["id"]
    _upload(api, filename="inv.pdf", content=PDF_BYTES, document_type="invoice",
            invoice_id=inv["id"])
    assert api.get("/api/exceptions", params={"type": "missing_document"}).json()["total"] == 0
    # Reject the delivery receipt → exception resurfaces
    api.patch(f"/api/documents/{doc_id}", json={"verification_status": "rejected"})
    exc = api.get("/api/exceptions", params={"type": "missing_document"}).json()
    assert exc["total"] == 1


# =========================================================================
# OCR FALLBACK — 2 tests
# =========================================================================


def test_ocr_unavailable_graceful(api):
    """Image upload without Tesseract → still 201, extraction_status='unavailable'."""
    r = _upload(api, filename="scan.png", content=PNG_BYTES, document_type="invoice")
    assert r.status_code == 201
    assert r.json()["extraction_status"] == "unavailable"


def test_pdf_ocr_unavailable_pdf(api):
    r = _upload(api, filename="doc.pdf", content=PDF_BYTES, document_type="invoice")
    assert r.status_code == 201
    assert r.json()["extraction_status"] == "unavailable_pdf"


# =========================================================================
# AUDIT CONTENT — 2 tests
# =========================================================================


def test_upload_audit_does_not_contain_raw_ocr_text(api, monkeypatch):
    """Even if OCR returns raw text, it must not appear in audit details."""
    from app.utils import ocr as ocr_mod

    def fake_extract(file_path, extension):
        return {"status": "extracted", "raw_text": "SECRET_DOCUMENT_TEXT_XYZ", "engine": "tesseract"}

    monkeypatch.setattr(ocr_mod, "extract_text", fake_extract)

    r = _upload(api, filename="doc.pdf", content=PDF_BYTES, document_type="invoice")
    doc_id = r.json()["id"]
    events = _audit_events("document.uploaded", entity_id=doc_id)
    assert len(events) == 1
    assert "SECRET_DOCUMENT_TEXT_XYZ" not in (events[0].details_json or "")


def test_upload_audit_no_original_filename(api):
    """original_filename must not appear in audit details."""
    r = _upload(
        api,
        filename="Acme_Corp_INV_2026.pdf",
        content=PDF_BYTES,
        document_type="invoice",
    )
    doc_id = r.json()["id"]
    events = _audit_events("document.uploaded", entity_id=doc_id)
    assert len(events) == 1
    details = events[0].details_json or ""
    assert "Acme_Corp" not in details
    assert "Acme" not in details
    assert "Acme_Corp_INV_2026.pdf" not in details


# =========================================================================
# FILENAME LENGTH SETTING — 1 test
# =========================================================================


def test_filename_length_respects_setting(api):
    original_max = cfg.settings.max_original_filename_length
    cfg.settings.max_original_filename_length = 20
    try:
        long_name = "a" * 50 + ".pdf"
        r = _upload(api, filename=long_name, content=PDF_BYTES, document_type="invoice")
        assert r.status_code == 201, r.text
        body = r.json()
        assert len(body["original_filename"]) == 20
        assert body["original_filename"].endswith(".pdf")
    finally:
        cfg.settings.max_original_filename_length = original_max
