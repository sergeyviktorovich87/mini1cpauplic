"""Standalone synthetic forward-only schema guard regression."""
import os,sqlite3,subprocess,sys,tempfile
from pathlib import Path
from illustrated_copy_guard import probe
from historical_fixture_source import historical_fixture_source
root = historical_fixture_source()
with tempfile.TemporaryDirectory(prefix="mini-illustrated-guard-") as work:
    db=Path(work)/"test.sqlite3"
    env=dict(os.environ,MINI_DB=str(db),MINI_HOST="testserver",MINI_PRODUCTION="0",MINI_SECRET_KEY="synthetic-test-root-only-not-for-production-123456789",PYTHONDONTWRITEBYTECODE="1")
    def run(*cmd):
        subprocess.run([sys.executable,"manage.py",*cmd],cwd=root,env=env,check=True,stdout=subprocess.DEVNULL)
    run("migrate","ledger","0021","--noinput")
    run("migrate","auth","--noinput")
    run("migrate","sessions","--noinput")
    run("shell","-c","from ledger.test_realization_paper import Paper; t=Paper('test_act_without_contract_remains_printable'); t.setUp(); i=t.prepare(); assert t.post('/paper',{'document':i}).status_code==201")
    state,fp=probe(db);assert state=="old"
    run("shell","-c","from django.db import connection;from django.db.migrations.executor import MigrationExecutor;e=MigrationExecutor(connection);t=[('ledger','0022_realization_illustrated_copy')];p=e.migration_plan(t);assert [(m.app_label,m.name,back) for m,back in p]==[('ledger','0022_realization_illustrated_copy',False)];e.migrate(t,plan=p)")
    assert probe(db)==("new-empty",fp)
    run("shell","-c","from django.test import Client;from ledger.models import RealizationPaper;from django.contrib.auth import get_user_model;import hashlib;c=Client();c.force_login(get_user_model().objects.get(username='a'));p=RealizationPaper.objects.get();r=c.get(f'/api/v1/orgs/{p.document.organization_id}/realizations/{p.document_id}/paper',{'revision':p.document.organization.revision},secure=True);assert r.status_code==200,r.content; assert hashlib.sha256(r.content).hexdigest()==p.digest")
    # Seed a second independently legal document, then insert a protected copy
    # through the application with committed WAL visible to the guard.
    run("shell","-c","from ledger.test_realization_copy import IllustratedCopy; from django.contrib.auth import get_user_model; from ledger.models import Organization, Party;from django.test import Client;t=IllustratedCopy('test_graphical_copy_both_forms_geometry_original_and_rotation');t.oa=Organization.objects.get(name='A');t.ob=Organization.objects.get(name='B');t.pa=Party.objects.filter(organization=t.oa).first();t.a=get_user_model().objects.get(username='a');t.b=get_user_model().objects.get(username='b');t.base=f'/api/v1/orgs/{t.oa.id}/realizations';t.c=Client(enforce_csrf_checks=True);t.c.force_login(t.a);t.c.get('/api/v1/session',secure=True);t.live();a=t.upload();i=t.paper(kind='act');r=t.select(i,{'stamp':a});assert r.status_code==201,r.content")
    assert probe(db)[0]=="new-protected"
    assert subprocess.run([sys.executable,str(Path(__file__).with_name("illustrated_copy_guard.py")),str(db),"old-compatible"],capture_output=True).returncode!=0
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT COUNT(*) FROM ledger_realizationillustratedcopy").fetchone()==(1,)
        c.execute("DROP TRIGGER mini_realization_copy_delete")
    try:probe(db)
    except ValueError:pass
    else:raise AssertionError("altered exact DDL accepted")
print("MINI_EXACT_0022_COPY_GUARD_OK")
