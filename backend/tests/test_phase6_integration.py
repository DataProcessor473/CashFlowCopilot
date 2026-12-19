from __future__ import annotations
from datetime import date, timedelta
import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from app.core.database import Base, get_db
from app.main import app
from app.models.audit_event import AuditEvent


def setup_api(tmp_path):
    engine=create_engine(f"sqlite:///{tmp_path/'phase6.db'}",connect_args={'check_same_thread':False,'timeout':5.0})
    @event.listens_for(engine,'connect')
    def _dis(dbapi,_record): dbapi.isolation_level=None
    @event.listens_for(engine,'begin')
    def _begin(conn): conn.exec_driver_sql('BEGIN IMMEDIATE')
    from app import models  # noqa
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine,class_=Session,autoflush=False,autocommit=False)
    def override():
        db=factory()
        try: yield db
        finally: db.close()
    app.dependency_overrides[get_db]=override
    return engine,factory,TestClient(app)


def test_phase6_route_baseline_is_23_paths_30_operations(tmp_path):
    engine,_,client=setup_api(tmp_path)
    try:
        schema=client.get('/openapi.json').json()
        paths=schema['paths']
        operations=sum(1 for methods in paths.values() for method in methods if method.lower() in {'get','post','put','patch','delete','options','head'})
        assert len(paths)==23 and operations==30
    finally:
        client.close(); app.dependency_overrides.clear(); engine.dispose()


def test_approval_is_local_only_and_does_not_call_network_sender(tmp_path,monkeypatch):
    engine,factory,client=setup_api(tmp_path)
    calls=[]
    def blocked_post(*args,**kwargs):
        calls.append((args,kwargs)); raise AssertionError('External network call is not allowed during approval')
    monkeypatch.setattr(httpx,'post',blocked_post)
    try:
        today=date.today()
        inv=client.post('/api/invoices',json={'invoice_number':'INV-LOCAL-1','customer_name':'Acme','issue_date':(today-timedelta(days=20)).isoformat(),'due_date':(today-timedelta(days=1)).isoformat(),'currency':'INR','total_amount':'100.00'}).json()
        draft=client.post('/api/action-drafts',json={'customer_name':'Acme','related_invoice_ids':[inv['id']],'draft_type':'payment_reminder','draft_text':'Please arrange payment.'}).json()
        result=client.post(f"/api/action-drafts/{draft['id']}/approve",json={})
        assert result.status_code==200 and result.json()['sent'] is False
        assert calls==[]
        db=factory()
        try:
            event_row=db.query(AuditEvent).filter_by(action='action_draft.approved',entity_id=draft['id']).one()
            assert 'false' in (event_row.details_json or '').lower()
        finally: db.close()
    finally:
        client.close(); app.dependency_overrides.clear(); engine.dispose()


def test_backend_contains_no_external_email_or_sms_sender():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / 'app'
    forbidden = ('smtplib', 'sendmail(', 'send_message(', 'twilio', 'sendgrid', 'smtp.gmail.com', 'graph.microsoft.com')
    for path in root.rglob('*.py'):
        source = path.read_text(encoding='utf-8-sig').lower()
        assert not any(token in source for token in forbidden), f'Unexpected external sender reference in {path.name}'


def test_concurrent_approvals_are_serialized_and_audited_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    engine, factory, client1 = setup_api(tmp_path)
    client2 = TestClient(app)
    try:
        today = date.today()
        inv = client1.post('/api/invoices', json={'invoice_number':'INV-CONCURRENT-1','customer_name':'Acme',
            'issue_date':(today-timedelta(days=20)).isoformat(),'due_date':(today-timedelta(days=1)).isoformat(),
            'currency':'INR','total_amount':'100.00'}).json()
        draft = client1.post('/api/action-drafts', json={'customer_name':'Acme','related_invoice_ids':[inv['id']],
            'draft_type':'payment_reminder','draft_text':'Please arrange payment.'}).json()
        path = f"/api/action-drafts/{draft['id']}/approve"
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(client.post, path, json={}) for client in (client1, client2)]
            responses = [future.result(timeout=10) for future in futures]
        assert all(response.status_code == 200 for response in responses)
        assert sorted(response.json()['idempotent'] for response in responses) == [False, True]
        db = factory()
        try:
            assert db.query(AuditEvent).filter_by(action='action_draft.approved', entity_id=draft['id']).count() == 1
        finally: db.close()
    finally:
        client1.close(); client2.close(); app.dependency_overrides.clear(); engine.dispose()
