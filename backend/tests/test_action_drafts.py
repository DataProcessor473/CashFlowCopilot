from __future__ import annotations
from datetime import date, timedelta
import json
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from app.core.database import Base, get_db
from app.main import app
from app.models.audit_event import AuditEvent

@pytest.fixture()
def api_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'drafts.db'}", connect_args={"check_same_thread": False, "timeout": 5.0})
    @event.listens_for(engine, 'connect')
    def _disable(dbapi_connection, _record): dbapi_connection.isolation_level = None
    @event.listens_for(engine, 'begin')
    def _begin(conn): conn.exec_driver_sql('BEGIN IMMEDIATE')
    from app import models  # noqa
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, class_=Session, autoflush=False, autocommit=False)
    def override():
        db=factory()
        try: yield db
        finally: db.close()
    app.dependency_overrides[get_db]=override
    with TestClient(app) as client: yield client, factory
    app.dependency_overrides.clear(); engine.dispose()


def make_invoice(api, number='INV-DRAFT-1', customer='Acme', due=None, draft=False):
    today=date.today()
    body={'invoice_number':number,'customer_name':customer,'issue_date':(today-timedelta(days=30)).isoformat(),
          'due_date':(due or today-timedelta(days=1)).isoformat(),'currency':'INR','total_amount':'1000.00','is_draft':draft}
    r=api.post('/api/invoices',json=body); assert r.status_code==201,r.text
    return r.json()

def payload(invoice_id, **overrides):
    b={'customer_name':'Acme','related_invoice_ids':[invoice_id],'draft_type':'payment_reminder','reason':'Overdue invoice','draft_text':'Please arrange payment.'}
    b.update(overrides); return b

def make_draft(api, invoice_id, **overrides):
    r=api.post('/api/action-drafts',json=payload(invoice_id,**overrides)); return r


def test_create_valid_overdue_payment_reminder(api_db):
    api,_=api_db; inv=make_invoice(api); r=make_draft(api,inv['id']); assert r.status_code==201,r.text
    assert r.json()['status']=='draft' and r.json()['related_invoice_ids']==[inv['id']]

def test_payment_reminder_rejects_not_overdue_invoice(api_db):
    api,_=api_db; inv=make_invoice(api,due=date.today()+timedelta(days=3)); assert make_draft(api,inv['id']).status_code==422

def test_payment_reminder_rejects_fully_paid_invoice(api_db):
    api,factory=api_db; inv=make_invoice(api)
    from app.models.payment_transaction import PaymentTransaction
    from app.models.payment_allocation import PaymentAllocation
    db=factory(); tx=PaymentTransaction(transaction_date=date.today(),amount_minor=100000,currency='INR',direction='in'); db.add(tx); db.flush()
    db.add(PaymentAllocation(payment_transaction_id=tx.id,invoice_id=inv['id'],allocated_amount_minor=100000,match_method='manual',status='confirmed')); db.commit(); db.close()
    assert make_draft(api,inv['id']).status_code==422

def test_create_rejects_wrong_customer(api_db):
    api,_=api_db; inv=make_invoice(api); assert make_draft(api,inv['id'],customer_name='Beta').status_code==422

def test_create_rejects_archived_invoice(api_db):
    api,_=api_db; inv=make_invoice(api); api.post(f"/api/invoices/{inv['id']}/archive")
    assert make_draft(api,inv['id']).status_code==422

def test_create_rejects_draft_invoice(api_db):
    api,_=api_db; inv=make_invoice(api,draft=True); assert make_draft(api,inv['id']).status_code==422

def test_create_rejects_duplicate_invoice_ids(api_db):
    api,_=api_db; inv=make_invoice(api); assert make_draft(api,inv['id'],related_invoice_ids=[inv['id'],inv['id']]).status_code==422

def test_create_missing_document_request_when_document_missing(api_db):
    api,_=api_db; inv=make_invoice(api,due=date.today()+timedelta(days=10))
    r=make_draft(api,inv['id'],draft_type='missing_document_request'); assert r.status_code==201,r.text

def test_missing_document_request_rejects_invoice_without_missing_exception(api_db):
    api,_=api_db; inv=make_invoice(api)
    import io
    file=b'%PDF-1.4\n%%EOF'
    for doc_type, filename in [('invoice','invoice.pdf'),('delivery_receipt','receipt.pdf')]:
        upload=api.post('/api/documents',data={'invoice_id':str(inv['id']),'document_type':doc_type},
                        files={'file':(filename,io.BytesIO(file),'application/pdf')})
        assert upload.status_code==201, upload.text
    r=make_draft(api,inv['id'],draft_type='missing_document_request')
    assert r.status_code==422

def test_create_other_draft_with_valid_invoice(api_db):
    api,_=api_db; inv=make_invoice(api); r=make_draft(api,inv['id'],draft_type='other'); assert r.status_code==201

def test_create_rejects_invalid_draft_type(api_db):
    api,_=api_db; inv=make_invoice(api); assert make_draft(api,inv['id'],draft_type='send_email').status_code==422

def test_create_rejects_blank_draft_text(api_db):
    api,_=api_db; inv=make_invoice(api); assert make_draft(api,inv['id'],draft_text='   ').status_code==422

def test_create_requires_at_least_one_invoice(api_db):
    api,_=api_db; assert api.post('/api/action-drafts',json={**payload(1),'related_invoice_ids':[]}).status_code==422

def test_create_rejects_missing_invoice_id(api_db):
    api,_=api_db; assert make_draft(api,999999).status_code==422

def test_create_rejects_mixed_eligibility_all_or_nothing(api_db):
    api,_=api_db; good=make_invoice(api,'INV-GOOD'); bad=make_invoice(api,'INV-FUTURE',due=date.today()+timedelta(days=5))
    r=make_draft(api,good['id'],related_invoice_ids=[good['id'],bad['id']]); assert r.status_code==422
    assert api.get('/api/action-drafts').json()['total']==0

def test_list_drafts_returns_created_draft(api_db):
    api,_=api_db; inv=make_invoice(api); make_draft(api,inv['id']); r=api.get('/api/action-drafts')
    assert r.status_code==200 and r.json()['total']==1

def test_list_drafts_filters_by_status(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json(); api.post(f"/api/action-drafts/{d['id']}/approve",json={})
    assert api.get('/api/action-drafts?status=approved').json()['total']==1
    assert api.get('/api/action-drafts?status=draft').json()['total']==0

def test_list_drafts_filters_by_customer(api_db):
    api,_=api_db; inv=make_invoice(api); make_draft(api,inv['id'])
    assert api.get('/api/action-drafts?customer_name=Acme').json()['total']==1
    assert api.get('/api/action-drafts?customer_name=Beta').json()['total']==0

def test_list_drafts_rejects_invalid_status(api_db):
    api,_=api_db; assert api.get('/api/action-drafts?status=sent').status_code==422

def test_get_draft_returns_detail(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json()
    assert api.get(f"/api/action-drafts/{d['id']}").json()['id']==d['id']

def test_get_draft_404(api_db):
    api,_=api_db; assert api.get('/api/action-drafts/99999').status_code==404

def test_patch_draft_text_and_reason(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json()
    r=api.patch(f"/api/action-drafts/{d['id']}",json={'draft_text':'Updated reminder','reason':'Reviewed'})
    assert r.status_code==200 and r.json()['draft_text']=='Updated reminder' and r.json()['reason']=='Reviewed'

def test_patch_empty_payload_is_noop(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json()
    assert api.patch(f"/api/action-drafts/{d['id']}",json={}).status_code==200

def test_patch_rejects_blank_text(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json()
    assert api.patch(f"/api/action-drafts/{d['id']}",json={'draft_text':' '}).status_code==422

def test_patch_approved_draft_rejected(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json(); api.post(f"/api/action-drafts/{d['id']}/approve",json={})
    assert api.patch(f"/api/action-drafts/{d['id']}",json={'draft_text':'x'}).status_code==409

def test_approve_draft_sets_status_and_sent_false(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json(); r=api.post(f"/api/action-drafts/{d['id']}/approve",json={})
    assert r.status_code==200 and r.json()['draft']['status']=='approved' and r.json()['sent'] is False

def test_reject_draft_sets_status(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json(); r=api.post(f"/api/action-drafts/{d['id']}/reject",json={})
    assert r.status_code==200 and r.json()['draft']['status']=='rejected' and r.json()['sent'] is False

def test_repeated_approval_is_idempotent(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json(); path=f"/api/action-drafts/{d['id']}/approve"
    api.post(path,json={}); r=api.post(path,json={}); assert r.status_code==200 and r.json()['idempotent'] is True

def test_repeated_rejection_is_idempotent(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json(); path=f"/api/action-drafts/{d['id']}/reject"
    api.post(path,json={}); r=api.post(path,json={}); assert r.status_code==200 and r.json()['idempotent'] is True

def test_approved_draft_cannot_be_rejected(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json(); api.post(f"/api/action-drafts/{d['id']}/approve",json={})
    assert api.post(f"/api/action-drafts/{d['id']}/reject",json={}).status_code==409

def test_rejected_draft_cannot_be_approved(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json(); api.post(f"/api/action-drafts/{d['id']}/reject",json={})
    assert api.post(f"/api/action-drafts/{d['id']}/approve",json={}).status_code==409

def test_reviewed_by_is_recorded(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json(); r=api.post(f"/api/action-drafts/{d['id']}/approve",json={'reviewed_by':'Krishna'})
    assert r.json()['draft']['reviewed_by']=='Krishna'

def test_approval_audit_is_written_once(api_db):
    api,factory=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json(); path=f"/api/action-drafts/{d['id']}/approve"
    api.post(path,json={}); api.post(path,json={}); db=factory()
    try: assert db.query(AuditEvent).filter_by(action='action_draft.approved',entity_id=d['id']).count()==1
    finally: db.close()

def test_rejection_audit_is_written_once(api_db):
    api,factory=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json(); path=f"/api/action-drafts/{d['id']}/reject"
    api.post(path,json={}); api.post(path,json={}); db=factory()
    try: assert db.query(AuditEvent).filter_by(action='action_draft.rejected',entity_id=d['id']).count()==1
    finally: db.close()



def test_patch_rejects_null_draft_text(api_db):
    api,_=api_db; inv=make_invoice(api); d=make_draft(api,inv['id']).json()
    assert api.patch(f"/api/action-drafts/{d['id']}",json={'draft_text':None}).status_code==422
