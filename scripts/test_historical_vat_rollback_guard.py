"""Run against an exact migrated synthetic database, never live state."""
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from historical_vat_rollback_guard import inspect_state

from historical_fixture_source import historical_fixture_source
root = historical_fixture_source()
code = '''
from ledger.tests import setup_org
from ledger.models import Party, InvoiceDraft, Invoice
from django.test import Client
from uuid import uuid4
u, _, o, _ = setup_org()
p=Party.objects.create(organization=o,name="Synthetic")
c=Client(enforce_csrf_checks=True); c.force_login(u); c.get("/api/v1/session",secure=True)
def post(path,payload):
 o.refresh_from_db(); return c.post(f"/api/v1/orgs/{o.id}/"+path,dict(expected_revision=o.revision,**payload),content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value,HTTP_IDEMPOTENCY_KEY=str(uuid4()))
data=dict(party=str(p.id),number=1,date="2025-12-20",due="2026-01-30",vat="22",contract="",lines=[dict(name="Тест",unit="шт",qty=1000,price=12000)])
r=post("drafts",dict(draft=None,invoice=data)); assert r.status_code==201,r.content
'''
with tempfile.TemporaryDirectory(prefix="mini-vat-guard-") as d:
    db = Path(d)/"test.sqlite3"
    env = dict(os.environ, MINI_DB=str(db), MINI_HOST="testserver", MINI_PRODUCTION="0", MINI_SECRET_KEY="synthetic-test-root-only-not-for-production-123456789", PYTHONDONTWRITEBYTECODE="1")
    def run(*cmd):
        subprocess.run([sys.executable,"manage.py",*cmd],cwd=root,env=env,check=True,stdout=subprocess.DEVNULL)
    run("migrate","ledger","0020","--noinput")
    run("migrate","auth","--noinput");run("migrate","sessions","--noinput")
    run("shell","-c",code)
    assert inspect_state(db)=="safe"
    # Hold a WAL connection open so a committed change remains in the WAL.
    with sqlite3.connect(db) as conn:
        assert conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]=="wal"
        conn.execute("PRAGMA wal_autocheckpoint=0")
        conn.execute("UPDATE ledger_invoicedraft SET data=json_set(data,'$.vat','20')");conn.commit()
        assert Path(str(db)+"-wal").stat().st_size>0
        assert inspect_state(db)=="protected"
        # Uncommitted edits must not cause a false safe result.
        conn.execute("UPDATE ledger_invoicedraft SET data=json_set(data,'$.vat','22')")
        assert inspect_state(db)=="protected"
        conn.rollback()
        conn.execute("UPDATE ledger_invoicedraft SET data=json_set(data,'$.vat',20)");conn.commit()
        assert inspect_state(db)=="unknown"
        conn.execute("UPDATE ledger_invoicedraft SET data=json_remove(data,'$.vat')");conn.commit()
        assert inspect_state(db)=="unknown"
        conn.execute("UPDATE ledger_invoicedraft SET data=json_set(data,'$.vat','22')");conn.commit()
        assert inspect_state(db)=="safe"
    # Real candidate issue removes the editable draft from rollback risk.
    issue=code.split('u, _, o, _ = setup_org()')[0]+'''
from django.contrib.auth import get_user_model
from ledger.models import Organization
u=get_user_model().objects.get(username="a");o=Organization.objects.get(name="A")
c=Client(enforce_csrf_checks=True); c.force_login(u); c.get("/api/v1/session",secure=True)
'''+code[code.index('def post('):code.index('data=dict(')]+'''
d=InvoiceDraft.objects.get(organization=o);r=post("drafts",dict(draft=str(d.pk),invoice=d.data|{"vat":"20"}));assert r.status_code==201,r.content
r=post("drafts/issue",dict(draft=str(d.pk)));assert r.status_code==201,r.content
assert Invoice.objects.get(pk=r.json()["id"]).vat=="20"
'''
    run("shell","-c",issue)
    assert inspect_state(db)=="safe"
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM django_migrations WHERE app='ledger' AND name='0020_stamp_assets'");conn.commit()
    assert inspect_state(db)=="unknown"
    assert inspect_state(Path(d)/"missing.sqlite3")=="unknown"
    link=Path(d)/"link.sqlite3";link.symlink_to(db);assert inspect_state(link)=="unknown"
print("MINI_HISTORICAL_VAT_GUARD_OK")
