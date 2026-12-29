"""Exact synthetic WAL fixture; standalone guard, not Docker."""
import os,sqlite3,subprocess,sys,tempfile
from pathlib import Path
from paper_rollback_guard import inspect_state
from historical_fixture_source import historical_fixture_source
root = historical_fixture_source()
with tempfile.TemporaryDirectory(prefix="mini-paper-guard-") as d:
    db=Path(d)/"test.sqlite3"
    env=dict(os.environ,MINI_DB=str(db),MINI_HOST="testserver",MINI_PRODUCTION="0",MINI_SECRET_KEY="synthetic-test-root-only-not-for-production-123456789",PYTHONDONTWRITEBYTECODE="1")
    def run(*cmd):subprocess.run([sys.executable,"manage.py",*cmd],cwd=root,env=env,check=True,stdout=subprocess.DEVNULL)
    run("migrate","ledger","0020","--noinput");run("migrate","auth","--noinput");run("migrate","sessions","--noinput")
    code="""from ledger.test_realization_paper import Paper; t=Paper("test_act_without_contract_remains_printable"); t.setUp(); i=t.prepare(contract=""); from ledger.models import InvoiceDraft; data=dict(party=str(t.pa.pk),number=91,date="2025-12-20",due="2026-01-30",vat="20",contract="",lines=[dict(name="Тест",unit="шт",qty=1000,price=12000)]); r=t.c.post(t.base.rsplit("/",1)[0]+"/drafts",dict(expected_revision=t.rev(),draft=None,invoice=data),content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=t.c.cookies["csrftoken"].value,HTTP_IDEMPOTENCY_KEY="714cd759-3cfa-49dc-8a58-da47f70b15ba"); assert r.status_code==201,r.content"""
    # On prior schema use old project prepare only; no paper endpoints.
    run("shell","-c",code)
    assert inspect_state(db)=="safe"
    assert inspect_state(db,same_schema=True)=="unknown"
    run("migrate","ledger","0021","--noinput")
    assert inspect_state(db)=="safe"
    assert inspect_state(db,same_schema=True)=="safe"
    with sqlite3.connect(db) as conn:
        assert conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]=="wal"
        conn.execute("PRAGMA wal_autocheckpoint=0")
        # reserve actual paper via authenticated API in another process; WAL stays visible.
        run("shell","-c",'''from django.contrib.auth import get_user_model
from ledger.models import Organization,RealizationDocument
from django.test import Client
from uuid import uuid4
o=Organization.objects.get(name="A");r=RealizationDocument.objects.get(organization=o);c=Client(enforce_csrf_checks=True);c.force_login(get_user_model().objects.get(username="a"));c.get("/api/v1/session",secure=True)
q=c.post(f"/api/v1/orgs/{o.id}/realizations/paper",dict(document=str(r.pk),expected_revision=o.revision),content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=c.cookies["csrftoken"].value,HTTP_IDEMPOTENCY_KEY=str(uuid4()));assert q.status_code==201,q.content''')
        assert Path(str(db)+"-wal").stat().st_size>0
        assert inspect_state(db)=="protected"
        rows_before=conn.execute("SELECT * FROM ledger_realizationpaper").fetchall()
        assert len(rows_before)==1
        assert inspect_state(db,same_schema=True)=="safe"
        assert conn.execute("SELECT * FROM ledger_realizationpaper").fetchall()==rows_before
        conn.execute("DELETE FROM django_migrations WHERE app='ledger' AND name='0021_realization_paper'");conn.commit()
        assert inspect_state(db)=="unknown"
        assert inspect_state(db,same_schema=True)=="unknown"
print("MINI_PAPER_WAL_ROLLBACK_GUARD_OK")
