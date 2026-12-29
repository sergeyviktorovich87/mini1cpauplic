"""Synthetic full SQLite migration rehearsal, exact .34 source required. No Docker or production path."""
import os,subprocess,sys,tempfile,sqlite3,hashlib
from pathlib import Path
from combined_0024_0025_graph_guard import probe
ROOT=Path(__file__).resolve().parents[1]
OLD=Path(sys.argv[1]).resolve()
assert OLD!=ROOT and (OLD/'ledger/migrations/0023_upd_footer_template.py').is_file() and not (OLD/'ledger/migrations/0024_invoice_line_classification.py').exists()
helper='''import json,os,sys
from pathlib import Path
import django
django.setup()
from django.contrib.auth import get_user_model
from django.test import Client
from django.db import transaction
from ledger.models import *
from ledger.test_realization import Realizations
from reportlab import rl_config
rl_config.invariant=1
stage=sys.argv[1]; base=Path(os.environ['PROOF'])
def check(r,status=201):
 assert r.status_code==status,(r.status_code,r.content[:500]);return r.json()
if stage=='seed':
 h=Realizations();h.setUp()
 bill=dict(expected_revision=h.rev(),party=str(h.pa.pk),number=None,date='2026-12-22',due='2026-12-22',vat='none',contract='Договор 1',lines=[dict(name='Монтаж',unit='усл',qty=230,price=395000)])
 inv=check(h.post('/invoices',bill))['id']
 act=check(h.post('/realizations',dict(expected_revision=h.rev(),draft=None,document=h.doc(invoice=inv))))['id'];check(h.prepare(act))
 goods=[dict(name='Товар',unit='шт',qty=1000,price=395000,kind='goods'),dict(name='Второй товар',unit='шт',qty=1000,price=10000,kind='goods')]
 upd=check(h.post('/realizations',dict(expected_revision=h.rev(),draft=None,document=h.doc(kind='upd2',lines=goods,transfer=h.transfer()))))['id'];check(h.prepare(upd))
 from ledger.realization import reserve_paper
 with transaction.atomic():reserve_paper(h.oa,{'document':upd})
 assert RealizationPaper.objects.get(document_id=upd).template=='realization-paper-v2'
 (base/'ids').write_text(json.dumps([inv,act,upd]))
else:
 h=Realizations();h.a=get_user_model().objects.get(username='a');h.oa=Organization.objects.get(name='A');h.pa=Party.objects.get(organization=h.oa);h.c=Client(enforce_csrf_checks=True);h.c.force_login(h.a);h.c.get('/api/v1/session',secure=True);h.base=f'/api/v1/orgs/{h.oa.id}'
 inv,act,upd=json.loads((base/'ids').read_text())
if stage in ('seed','new-read','old-read'):
 for key,path in [('invoice',f'/invoices/{inv}/pdf'),('act',f'/realizations/{act}/preview'),('upd',f'/realizations/{upd}/preview')]:
  r=h.c.get(h.base+path,{'revision':h.rev()},secure=True);assert r.status_code==200 and r.content.startswith(b'%PDF'),(key,r.status_code,r.content[:300]);(base/(stage+'-'+key+'.pdf')).write_bytes(r.content)
 from ledger.realization import paper_snapshot
 from ledger.realization_paper import print_paper_specimen
 p=RealizationPaper.objects.get(document_id=upd);pdf=print_paper_specimen(paper_snapshot(p.document,p.template),activated=True);assert __import__('hashlib').sha256(pdf).hexdigest()==p.digest;(base/(stage+'-upd-paper.pdf')).write_bytes(pdf)
elif stage=='typed-draft':
 d=check(h.post('/drafts',dict(expected_revision=h.rev(),draft=None,invoice=dict(party=str(h.pa.pk),number=None,date='2026-12-22',due='2026-12-22',vat='none',contract='Договор 1',lines=[dict(name='Монтаж',unit='усл',qty=230,price=395000,kind='service',code='TEST')]))))['id'];(base/'draft').write_text(d)
elif stage=='typed-issued':
 check(h.post('/drafts/issue',dict(expected_revision=h.rev(),draft=(base/'draft').read_text())))
elif stage in ('defaults','clear-defaults'):
 defaults={'seller_name':'Вымышленный','seller_position':'Директор','seller_authority':'Тест'} if stage=='defaults' else dict.fromkeys(('seller_name','seller_position','seller_authority'),'')
 p=OrganizationProfile.objects.get(organization=h.oa);check(h.post('/profile',dict(expected_revision=h.rev(),profile=p.data,demo=p.demo,realization_defaults=defaults)))
'''
MIG='''import django,sys
django.setup()
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
x=MigrationExecutor(connection);targets=x.loader.graph.leaf_nodes() if sys.argv[1]=='all' else [('ledger','0024_invoice_line_classification')];p=x.migration_plan(targets);got=[(m.app_label,m.name,back) for m,back in p];expected={'mid':[('ledger','0024_invoice_line_classification',False)],'all':[('ledger','0025_realization_signer_defaults',False)] if sys.argv[2]=='mid' else [('ledger','0024_invoice_line_classification',False),('ledger','0025_realization_signer_defaults',False)],'retry':[]};want=expected['retry' if sys.argv[2]=='retry' else sys.argv[1]];assert got==want,(got,want);x.migrate(targets,plan=p)
'''
with tempfile.TemporaryDirectory(prefix='mini35-guard-') as name:
 d=Path(name);db=d/'fixture.sqlite';env=dict(os.environ,MINI_DB=str(db),MINI_HOST='testserver',MINI_SECRET_KEY='synthetic-rehearsal-not-production-1234567890123456789012345',PYTHONDONTWRITEBYTECODE='1',PROOF=name,DJANGO_SETTINGS_MODULE='config.settings');
 def run(source,args):subprocess.run([sys.executable,*args],cwd=source,env=env,check=True,stdout=subprocess.DEVNULL)
 run(OLD,['manage.py','migrate','--noinput']);run(OLD,['-c',helper,'seed']);state,before=probe(db);assert state=='old';print('EXACT_PRE_GRAPH_AND_V2_OK')
 run(ROOT,['-c',MIG,'mid','old']);assert probe(db)==('mid',before);print('MID_GRAPH_FINGERPRINT_OK')
 run(ROOT,['-c',MIG,'all','mid']);assert probe(db)==('new-compatible',before);print('FINAL_GRAPH_FINGERPRINT_OK')
 run(ROOT,['-c',MIG,'all','retry']);assert probe(db)==('new-compatible',before);print('IDEMPOTENT_RETRY_NO_CHANGE_OK')
 run(ROOT,['-c',helper,'new-read']);run(OLD,['-c',helper,'old-read'])
 for key in ('invoice','act','upd','upd-paper'):
  old=(d/('seed-'+key+'.pdf')).read_bytes();assert old==(d/('new-read-'+key+'.pdf')).read_bytes()==(d/('old-read-'+key+'.pdf')).read_bytes();print('PDF_PRESERVED',key,hashlib.sha256(old).hexdigest())
 def copy_db(to):
  with sqlite3.connect(db) as a,sqlite3.connect(to) as b:a.backup(b)
 copy_db(d/'baseline');
 def restore_synthetic():
  with sqlite3.connect(d/'baseline') as a,sqlite3.connect(db) as b:a.backup(b)
 run(ROOT,['-c',helper,'typed-draft']);assert probe(db)[0]=='new-protected';print('TYPED_DRAFT_VETO')
 run(ROOT,['-c',helper,'typed-issued']);assert probe(db)[0]=='new-protected';print('TYPED_ISSUED_VETO')
 restore_synthetic();run(ROOT,['-c',helper,'defaults']);assert probe(db)[0]=='new-protected';print('DEFAULTS_VETO')
 run(ROOT,['-c',helper,'clear-defaults']);assert probe(db)[0]=='new-protected';print('CLEARED_DEFAULTS_RECEIPT_VETO')
 restore_synthetic();
 with sqlite3.connect(db) as c:c.execute('CREATE TABLE synthetic_drift(id integer)')
 try:probe(db)
 except ValueError:print('DDL_DRIFT_VETO')
 else:raise AssertionError('DDL drift accepted')
print('MINI_0024_0025_SYNTHETIC_PROOF_OK')
