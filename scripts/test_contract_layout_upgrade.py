"""Synthetic forward rehearsal from an explicitly supplied exact alpha35 source tree.

Uses a fresh temporary SQLite database; never touches an existing deployment.
"""
import argparse, hashlib, os, sqlite3, subprocess, sys, tempfile
from pathlib import Path

p=argparse.ArgumentParser();p.add_argument('--base-source',type=Path,required=True);a=p.parse_args()
root=Path(__file__).resolve().parents[1];base=a.base_source.resolve();assert base!=root
seed=r'''
from ledger.tests import setup_org
from ledger.test_stamp_assets import acct,number,png
from ledger.models import Party,PartyDetails,OrganizationProfile,Invoice
from django.test import Client
from django.utils import timezone
from uuid import uuid4
from pathlib import Path
from unittest.mock import patch
import os
u,_,org,_=setup_org();pr=OrganizationProfile.objects.get(organization=org);bic='123456789';pr.demo=False;pr.data.update(inn=number('123456789',[2,4,10,3,5,9,4,6,8]),kpp='123456789',address='Адрес поставщика',bank='Синтетический банк',bic=bic,acc=acct(bic,'1234567890123456789'),corr=acct(bic,'1234567890123456789',True));pr.save()
party=Party.objects.create(organization=org,name='Покупатель');PartyDetails.objects.create(party=party,data=dict(name='Покупатель',inn=number('987654321',[2,4,10,3,5,9,4,6,8]),kpp='987654321',address='Адрес покупателя',phone='',email='',contract='Исторический договор'))
c=Client(enforce_csrf_checks=True);c.force_login(u);c.get('/api/v1/session',secure=True);url=f'/api/v1/orgs/{org.pk}'
def post(path,body):
 org.refresh_from_db();r=c.post(url+path,dict(body,expected_revision=org.revision),content_type='application/json',secure=True,HTTP_ORIGIN='https://testserver',HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value,HTTP_IDEMPOTENCY_KEY=str(uuid4()));assert r.status_code==201,(path,r.content);return r.json()
today=timezone.localdate().isoformat();asset=post('/print-assets',dict(kind='stamp',mime='image/png',image=png()))['asset'];line=dict(name='Монтаж',unit='шт',qty=230,price=395000,kind='service');body=dict(party=str(party.pk),number=11,date=today,due=today,vat='none',contract='Исторический договор',lines=[line],print_assets={'stamp':asset});i=post('/invoices',body)['id'];post('/drafts',dict(draft=None,invoice=body|{'number':12,'contract':'Сохранённый черновик'}));post('/movements',dict(party=str(party.pk),invoice=i,kind='pay',date=today,value=1000,reference='Оплата',contract=body['contract']))
doc=dict(party=str(party.pk),invoice=i,kind='act',date=today,event_date=today,number=None,contract=body['contract'],vat='none',lines=[line],seller_position='Директор',seller_name='Иванов И.И.',buyer_position='Директор',buyer_name='Петров П.П.');r=post('/realizations',dict(draft=None,document=doc))['id'];post('/realizations/prepare',dict(draft=r))
org.refresh_from_db()
with patch('reportlab.rl_config.invariant',1):
 r=c.get(url+'/invoices/'+i+'/pdf',{'revision':org.revision},secure=True)
assert r.status_code==200,r.content;Path(os.environ['PROOF_PDF']).write_bytes(r.content)
'''
verify=r'''
from ledger.models import Invoice,InvoiceDraft,PartyContract,PrintLayoutVersion,InvoiceLayoutSnapshot,CopyLayoutSnapshot,Movement,RealizationDocument
from django.test import Client
from django.contrib.auth import get_user_model
from pathlib import Path
from unittest.mock import patch
import os
assert not PartyContract.objects.exists() and not PrintLayoutVersion.objects.exists() and not InvoiceLayoutSnapshot.objects.exists() and not CopyLayoutSnapshot.objects.exists()
i=Invoice.objects.get();assert i.contract=='Исторический договор' and i.total==90850;assert InvoiceDraft.objects.get().data['contract']=='Сохранённый черновик';assert Movement.objects.get().value==1000;assert RealizationDocument.objects.get().data['contract']==i.contract
c=Client();c.force_login(get_user_model().objects.get(username='a'))
with patch('reportlab.rl_config.invariant',1):
 r=c.get(f'/api/v1/orgs/{i.organization_id}/invoices/{i.pk}/pdf',{'revision':i.organization.revision},secure=True)
assert r.status_code==200,r.content;assert r.content==Path(os.environ['PROOF_PDF']).read_bytes()
'''
def db_snapshot(path):
    with sqlite3.connect(path) as c:
        assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
        assert not c.execute('PRAGMA foreign_key_check').fetchall()
        return {name:c.execute(f'SELECT * FROM "{name}" ORDER BY rowid').fetchall() for (name,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'ledger_%' ORDER BY name")}
with tempfile.TemporaryDirectory(prefix='mini1c-contract-layout-upgrade-') as td:
    work=Path(td);db=work/'ledger.sqlite3';env=os.environ.copy();env.update(MINI_SECRET_KEY='synthetic-key-for-layout-test-long-0123456789-abcdefghijk',MINI_HOST='testserver',MINI_PRODUCTION='0',MINI_WORKSPACES_ENABLED='0',MINI_DB=str(db),PROOF_PDF=str(work/'before.pdf'))
    def run(cwd,*args):subprocess.run([sys.executable,'manage.py',*args],cwd=cwd,env=env,check=True)
    run(base,'migrate','--noinput');run(base,'shell','-c',seed)
    before=db_snapshot(db)
    with sqlite3.connect(db) as c:assert c.execute("SELECT name FROM django_migrations WHERE app='ledger' ORDER BY id DESC LIMIT 1").fetchone()==('0025_realization_signer_defaults',)
    run(root,'migrate','--noinput');after=db_snapshot(db)
    assert all(after.get(name)==rows for name,rows in before.items()),'Old ledger table rows changed'
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT name FROM django_migrations WHERE app='ledger' ORDER BY id DESC LIMIT 3").fetchall()==[('0028_party_contract_directory',),('0027_print_layout_issue_prototype',),('0026_print_layout_prototype',)]
        assert not c.execute('PRAGMA foreign_key_check').fetchall()
    run(root,'shell','-c',verify)
    print('CONTRACT_LAYOUT_FORWARD_UPGRADE_OK',len(before),'historical tables unchanged; PDF SHA256',hashlib.sha256((work/'before.pdf').read_bytes()).hexdigest())
