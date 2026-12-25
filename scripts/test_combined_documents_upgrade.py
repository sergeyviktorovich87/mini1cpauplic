"""Real, isolated alpha11 -> combined-document migration/rollback rehearsal.

Only synthetic temporary file databases. No live mounts, no installer, no
schema reversal, no restore over a serving database.
"""
import argparse, hashlib, os, sqlite3, subprocess, sys, tempfile
from pathlib import Path
from combined_documents_rollback_guard import safe_to_serve_alpha11, inspect_state, NEW
from backup import snapshot

new = Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument("--old",type=Path,required=True)
args=parser.parse_args()
old=args.old.resolve()
assert old != new and hashlib.sha256((old/"MANIFEST.sha256").read_bytes()).hexdigest()=="3dc4cd5547661ab210d7d710694a162862e2b7ee17801c8bdf8b1860804a5f14"
subprocess.run(["sha256sum","--strict","-c","MANIFEST.sha256"],cwd=old,stdout=subprocess.DEVNULL,check=True)
def run(tree, db,*args):
    env=dict(os.environ, MINI_SECRET_KEY="synthetic-combined-docs-only-1234567890-abcdefghijklmnopqrstuv",MINI_HOST="testserver",MINI_DB=str(db),MINI_PRODUCTION="0",MINI_WORKSPACES_ENABLED="0",PYTHONDONTWRITEBYTECODE="1")
    return subprocess.check_output([sys.executable,"manage.py",*args],cwd=tree,env=env,text=True)
def shell(tree,db,code):return run(tree,db,"shell","-c",code)
def digest(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def migration_set(db):
    with sqlite3.connect(db) as c:
        assert c.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
        assert c.execute("PRAGMA foreign_key_check").fetchall()==[]
        return set(c.execute("SELECT app,name FROM django_migrations"))
common="""
from django.test import Client
from uuid import uuid4
from ledger.models import *
from django.contrib.auth import get_user_model
from django.utils import timezone
from unittest.mock import patch
from hashlib import sha256
today=timezone.localdate().isoformat()
def login(user):
 c=Client(enforce_csrf_checks=True);c.force_login(user);c.get('/api/v1/session',secure=True);return c
def post(c,o,path,payload):
 o.refresh_from_db()
 return c.post(f'/api/v1/orgs/{o.id}/'+path,dict(expected_revision=o.revision,**payload),content_type='application/json',secure=True,HTTP_ORIGIN='https://testserver',HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value,HTTP_IDEMPOTENCY_KEY=str(uuid4()))
def get(c,o,path,params={}):
 return c.get(f'/api/v1/orgs/{o.id}/'+path,params,secure=True)
def pdf(c,o,i):
 o.refresh_from_db()
 with patch('reportlab.rl_config.invariant',1):r=get(c,o,f'invoices/{i.id}/pdf',{'revision':o.revision})
 assert r.status_code==200,r.content[:100]
 return sha256(r.content).hexdigest()
"""
setup=common+"""
from ledger.tests import setup_org
a,b,oa,ob=setup_org()
for user,o in ((a,oa),(b,ob)):
 p=Party.objects.create(organization=o,name='Синтетический покупатель '+o.name)
 c=login(user)
 payload=dict(party=str(p.id),number=1,date=today,due=today,vat='none',contract='Договор 1',lines=[dict(name='Монтаж',unit='усл',qty=230,price=395000)])
 r=post(c,o,'invoices',payload);assert r.status_code==201,r.content
 r=post(c,o,'drafts',dict(draft=None,invoice=payload|{'number':2}));assert r.status_code==201,r.content
 Movement.objects.create(party=p,kind='pay',date=today,value=5000,reference='Синтетическая оплата')
print('SETUP_OK')
"""
smoke=common+"""
a,b=[get_user_model().objects.get(username=x) for x in ('a','b')]
oa,ob=[Organization.objects.get(name=x) for x in ('A','B')]
for user,o,other in ((a,oa,ob),(b,ob,oa)):
 c=login(user);i=Invoice.objects.get(organization=o,number=1)
 assert i.total==90850 and Party.objects.filter(organization=o).count()==1
 assert Movement.objects.filter(party__organization=o).count()==1 and InvoiceDraft.objects.filter(organization=o).count()==1
 assert get(c,other,'invoices').status_code==404
 print('PDF',o.name,pdf(c,o,i))
"""
realization=common+"""
a,b=[get_user_model().objects.get(username=x) for x in ('a','b')]
oa,ob=[Organization.objects.get(name=x) for x in ('A','B')]
a_client,b_client=login(a),login(b)
p=Party.objects.get(organization=oa);i=Invoice.objects.get(organization=oa)
lines=[dict(name='Монтаж',unit='усл',qty=230,price=395000,kind='service')]
doc=dict(party=str(p.id),invoice=str(i.id),kind='act',date=today,event_date=today,number=None,contract='Договор 1',vat='none',lines=lines,seller_position='Директор',seller_name='Иванов И.И.',buyer_position='Директор',buyer_name='Петров П.П.')
r=post(a_client,oa,'realizations',dict(draft=None,document=doc));assert r.status_code==201,r.content
rid=r.json()['id']
assert get(a_client,oa,'realizations').json()['count']==1
assert get(b_client,ob,'realizations').json()['count']==0
assert get(b_client,oa,'realizations').status_code==404
assert get(b_client,ob,f'realizations/{rid}').status_code==404
print('DRAFT_ID',rid)
"""
prepare=common+"""
a=get_user_model().objects.get(username='a');o=Organization.objects.get(name='A');c=login(a);rid=str(RealizationDocument.objects.get(organization=o).id)
r=post(c,o,'realizations/prepare',dict(draft=rid));assert r.status_code==201,r.content
o.refresh_from_db();r=get(c,o,f'realizations/{rid}/preview',{'revision':o.revision});assert r.status_code==200 and r.content.startswith(b'%PDF')
assert Movement.objects.count()==2
print('REALIZATION_PREPARED_OK')
"""
asset=common+"""
from ledger.test_stamp_assets import acct,number,png
a,b=[get_user_model().objects.get(username=x) for x in ('a','b')]
oa,ob=[Organization.objects.get(name=x) for x in ('A','B')]
c,other=login(a),login(b)
p=OrganizationProfile.objects.get(organization=ob);bic='123456789'
p.demo=False;p.data.update(inn=number('123456789',[2,4,10,3,5,9,4,6,8]),kpp='123456789',bank='Синтетический банк',bic=bic,acc=acct(bic,'1234567890123456789'),corr=acct(bic,'1234567890123456789',True));p.save()
r=post(other,ob,'print-assets',dict(kind='stamp',mime='image/png',image=png()));assert r.status_code==201,r.content
assert get(c,oa,'print-assets').json()['assets']=={}
assert get(c,ob,'print-assets').status_code==404
assert get(other,ob,'print-assets').json()['assets']['stamp']==r.json()['asset']
assert PrintAsset.objects.count()==1
print('ASSET_CREATED_OK')
"""
def pdf_digests(tree,db):return [l for l in shell(tree,db,smoke).splitlines() if l.startswith("PDF ")]
with tempfile.TemporaryDirectory(prefix="mini-combined-rehearsal-") as tmp:
    t=Path(tmp);db=t/"original.sqlite3";before=t/"backup.sqlite3";trial=t/"trial.sqlite3"
    run(old,db,"migrate","--noinput")
    assert "SETUP_OK" in shell(old,db,setup)
    exact_old=migration_set(db); old_pdf=pdf_digests(old,db)
    assert len(old_pdf)==2 and safe_to_serve_alpha11(db)
    # All writers exited. Verified backup + separate migration rehearsal copy.
    snapshot(db,before); backup_hash=digest(before); snapshot(before,trial)
    assert safe_to_serve_alpha11(before)
    plan=shell(new,trial,"from django.db import connection; from django.db.migrations.executor import MigrationExecutor; x=MigrationExecutor(connection); p=x.migration_plan(x.loader.graph.leaf_nodes()); assert [(m.app_label,m.name,back) for m,back in p]=="+repr([("ledger",m,False) for m in NEW])+";print('EXACT_PLAN_OK')")
    assert "EXACT_PLAN_OK" in plan
    run(new,trial,"migrate","--noinput")
    assert migration_set(trial)-exact_old=={("ledger",n) for n in NEW}
    assert exact_old<=migration_set(trial)
    assert pdf_digests(new,trial)==old_pdf and safe_to_serve_alpha11(trial)
    assert pdf_digests(old,trial)==old_pdf  # clean rollback: exact old source, additive schema, unchanged PDFs
    # Fresh migrated DB and partial/corrupt/missing schemas fail closed.
    fresh=t/"fresh.sqlite3";run(new,fresh,"migrate","--noinput");assert safe_to_serve_alpha11(fresh)
    partial=t/"partial.sqlite3";snapshot(trial,partial)
    with sqlite3.connect(partial) as c:c.execute("DROP TRIGGER invoiceprintasset_no_delete")
    assert not safe_to_serve_alpha11(partial) and inspect_state(partial,inspect_documents_only=True)=="unknown"
    mapped=t/"workspace.sqlite3";snapshot(trial,mapped)
    shell(new,mapped,"from ledger.models import Workspace; from django.contrib.auth import get_user_model; Workspace.objects.create(name='Synthetic workspace',owner=get_user_model().objects.get(username='a'))")
    assert not safe_to_serve_alpha11(mapped)
    assert safe_to_serve_alpha11(mapped,inspect_documents_only=True)
    assert not safe_to_serve_alpha11(t/"missing")
    link=t/"link";link.symlink_to(trial);assert not safe_to_serve_alpha11(link)
    # Committed WAL-only mutation cannot be missed, even with no print asset row.
    wal=t/"wal.sqlite3";snapshot(trial,wal)
    with sqlite3.connect(wal) as c:
        assert c.execute("PRAGMA journal_mode=WAL").fetchone()==("wal",)
        c.execute("PRAGMA wal_autocheckpoint=0")
        c.execute("UPDATE ledger_invoicedraft SET data=json_set(data,'$.print_assets',json(?)) WHERE id=(SELECT id FROM ledger_invoicedraft LIMIT 1)",('{"stamp":"synthetic-reference"}',))
        c.commit()
        assert Path(str(wal)+"-wal").stat().st_size>0 and not safe_to_serve_alpha11(wal) and inspect_state(wal,inspect_documents_only=True)=="protected"
        c.execute("UPDATE ledger_invoicedraft SET data=json_remove(data,'$.print_assets')"); c.commit()
        assert safe_to_serve_alpha11(wal)
    # Separate copies: each single feature, including draft-only, blocks rollback.
    rd=t/"realization.sqlite3";snapshot(trial,rd)
    assert "DRAFT_ID" in shell(new,rd,realization);assert not safe_to_serve_alpha11(rd)
    assert inspect_state(rd,inspect_documents_only=True)=="protected"
    assert "REALIZATION_PREPARED_OK" in shell(new,rd,prepare);assert not safe_to_serve_alpha11(rd)
    pa=t/"asset.sqlite3";snapshot(trial,pa)
    assert "ASSET_CREATED_OK" in shell(new,pa,asset);assert not safe_to_serve_alpha11(pa)
    # Both features side by side, isolated organizations, old PDF unchanged.
    assert "ASSET_CREATED_OK" in shell(new,rd,asset);assert not safe_to_serve_alpha11(rd)
    assert pdf_digests(new,rd)==old_pdf
    assert digest(before)==backup_hash and migration_set(db)==exact_old
    assert pdf_digests(old,db)==old_pdf and safe_to_serve_alpha11(db)
print("COMBINED_DOCUMENTS_EXACT_ALPHA11_REHEARSAL_OK")
