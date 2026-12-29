"""Synthetic preview PDF tests; no actual accounting or external data."""
from io import BytesIO
from pathlib import Path
import os,shutil,subprocess
from xml.etree import ElementTree as ET
from django.test import override_settings
from . import models as M
from .test_reconciliation_reviews import ReviewPersistenceTests
from .reconciliation_preview_pdf import render,TITLE,NOTICE
from .finance import Reject

def extract(pdf,mode='-layout'):
    return subprocess.run(['pdftotext',mode,'-','-'],input=pdf,check=True,stdout=subprocess.PIPE).stdout.decode()

@override_settings(WORKSPACES_ENABLED=False)
class ReconciliationPreviewTests(ReviewPersistenceTests):
    def preview_pdf(self,sid):
        return self.request('snapshot/'+sid+'/preview.pdf')
    def assert_geometry(self,pdf,pages=None):
        root=ET.fromstring(extract(pdf,'-bbox'))
        elements=root.findall('.//{*}page')
        if pages is not None:self.assertEqual(len(elements),pages)
        self.assertTrue(elements)
        for page in elements:
            self.assertAlmostEqual(float(page.attrib['width']),595.276,places=1)
            self.assertAlmostEqual(float(page.attrib['height']),841.89,places=1)
            words=page.findall('.//{*}word')
            self.assertTrue(words)
            for w in words:
                assert 40<=float(w.attrib['xMin'])<=float(w.attrib['xMax'])<=555,(w.text,w.attrib)
                assert 15<=float(w.attrib['yMin'])<=float(w.attrib['yMax'])<=825,(w.text,w.attrib)
        return len(elements)

    def test_preview_frozen_auth_and_geometry(self):
        old=self.post('/statement-documents',dict(document=None,party=str(self.p.pk),number=None,date='2026-01-04',**{'from':'2026-01-01','to':'2026-01-04'},contract='Contract'))['id']
        from reportlab import rl_config
        from unittest.mock import patch
        def old_pdf():
            with patch.object(rl_config,'invariant',1):
                x=self.c.get(self.base+'/statement-documents/'+old+'/pdf',{'revision':M.Organization.objects.get(pk=self.o.pk).revision},secure=True,HTTP_X_MINI_ACTOR=str(self.u.pk))
                assert x.status_code==200,x.content[:100]
                return x.content
        old_bytes=old_pdf()
        counts=(M.Movement.objects.count(),M.Invoice.objects.count(),M.StatementDocument.objects.count(),M.BankOperation.objects.count())
        saved=self.save(self.confirm());sid=saved['id']
        x=self.preview_pdf(sid)
        assert x.status_code==200,x.content[:100]
        self.assertEqual(x['Content-Type'],'application/pdf')
        self.assertEqual(x['Cache-Control'],'private, no-store')
        before=x.content
        self.assertEqual(before,self.preview_pdf(sid).content)
        self.p.name='Changed later';self.p.save(update_fields=['name'])
        self.o.name='Changed seller later';self.o.save(update_fields=['name'])
        self.assertEqual(before,self.preview_pdf(sid).content)
        self.assertEqual(old_bytes,old_pdf())
        # A conflicting current BIC prevents a fresh calculation but may not
        # alter or hide authenticated frozen documents from the former bank.
        from .test_bank import PROFILE
        M.OrganizationProfile.objects.filter(organization=self.o).update(data=PROFILE|{'bic':'112345678','bank':'Synthetic changed bank'})
        q=self.request(f'inventory?party={self.p.pk}&baseline=2026-01-01&from=2026-01-01&to=2026-01-04')
        self.assertEqual((q.status_code,q.json()['error']),(409,'bank_account_identity_conflict'))
        self.assertEqual(before,self.preview_pdf(sid).content)
        self.assertEqual(old_bytes,old_pdf())
        self.assertEqual(counts,(M.Movement.objects.count(),M.Invoice.objects.count(),M.StatementDocument.objects.count(),M.BankOperation.objects.count()))
        other=M.Organization.objects.create(name='Other org');M.Membership.objects.create(user=self.u,organization=other,role='owner')
        self.assertEqual(self.c.get(f'/api/v1/orgs/{other.pk}/bank/reconciliation/snapshot/{sid}/preview.pdf',secure=True,HTTP_X_MINI_ACTOR=str(self.u.pk)).status_code,404)
        self.assertEqual(self.c.get(self.base+'/bank/reconciliation/snapshot/'+sid+'/preview.pdf',secure=True).status_code,401)
        self.assertEqual(self.preview_pdf(str(self.p.pk)).status_code,404)
        M.Membership.objects.filter(user=self.u,organization=self.o).update(role='viewer')
        self.assertEqual(self.preview_pdf(sid).status_code,403)
        if shutil.which('pdftotext'):
            txt=extract(before)
            for item in (TITLE,NOTICE,'Сальдо на начало: 5,00','Дебет: 101,00','Кредит: 2,00','Сальдо на конец: 104,00','Synthetic customer','Synthetic test seller'):
                assert item in txt,(item,txt)
            self.assertNotIn('От организации:',txt);self.assertNotIn('От контрагента:',txt)
            self.assertNotIn('Changed later',txt)
            self.assertEqual(txt.count('Банковская операция'),3)
            self.assertIn('Акт № 1',txt)
            self.assertNotIn('act 1',txt)
            self.assert_geometry(before,1)
        if os.getenv('MINI_SYNTHETIC_PREVIEW_SAMPLE'):
            Path(os.environ['MINI_SYNTHETIC_PREVIEW_SAMPLE']).write_bytes(before)

    def test_multipage_preview_and_integrity(self):
        sid=self.save(self.confirm())['id']
        saved=self.request('snapshot/'+sid).json()['data']
        base=saved['rows'][0]
        rows=[dict(base,id='legacy:'+str(i),reference='Синтетическая операция '+str(i),contract='Договор проверки',kind='sale',value=12345678) for i in range(90)]
        d=dict(saved,rows=rows,count=len(rows),start=-500,debit=12345678*90,credit=0,end=-500+12345678*90)
        pdf=render(d)
        self.assertEqual(pdf,render(d))
        if shutil.which('pdftotext'):
            n=self.assert_geometry(pdf)
            assert n>1,n
            txt=extract(pdf)
            self.assertEqual(txt.count(NOTICE),n)
            self.assertEqual(txt.count('Синтетическая операция'),90)
            self.assertIn('Сальдо на конец:',txt)
            self.assertIn('−5,00',txt)
        with self.assertRaises(Reject):render(dict(d,end=d['end']+1))
        with self.assertRaises(Reject):render(dict(d,rows=rows+[rows[0]],count=91))

    def test_large_frozen_snapshot_is_not_corruption(self):
        # Current projection blocks export above 1000. Emulate an otherwise
        # well-formed frozen snapshot from a future producer using a synthetic
        # persistence fixture, not a bypass in the ordinary production API.
        from .bank_parser import digest
        confirmed=self.confirm()
        review=M.BankReconciliationReview.objects.get(pk=confirmed['id'])
        rows=[dict(id='legacy:'+str(i),date='2026-01-02',kind='sale',value=100,
                   reference='Synthetic large calculation',contract='Contract') for i in range(1001)]
        data=dict(version='bank-reconciliation-data-v1',status='calculation_saved',organization=str(self.o.pk),seller=self.o.name,
                  party=str(self.p.pk),buyer=self.p.name,baseline='2026-01-01',**{'from':'2026-01-01','to':'2026-01-04'},
                  source_digest=review.source_digest,snapshot_digest=review.preview_digest,start=500,debit=100100,
                  credit=0,end=100600,count=1001,rows=rows)
        snap=M.BankReconciliationSnapshot.objects.create(review=review,digest=review.preview_digest,data_digest=digest(data),data=data)
        sid=str(snap.pk)
        before=self.request('snapshot/'+sid)
        assert before.status_code==200,before.content
        old=M.StatementDocument.objects.count()
        response=self.preview_pdf(sid)
        assert (response.status_code,response.json().get('error'))==(409,'preview_layout_limit'),(response.status_code,response.content)
        assert response['Content-Type']!='application/pdf'
        self.assertEqual(self.request('snapshot/'+sid).json(),before.json())
        self.assertEqual(M.BankReconciliationSnapshot.objects.get(pk=sid).data,data)
        self.assertEqual(M.StatementDocument.objects.count(),old)
        self.assertEqual(self.c.get(self.base+'/bank/reconciliation/snapshot/'+sid+'/preview.pdf',secure=True).status_code,401)
        M.Membership.objects.filter(user=self.u,organization=self.o).update(role='viewer')
        self.assertEqual(self.preview_pdf(sid).status_code,403)

    def test_reference_localization_is_narrow(self):
        from .reconciliation_preview_pdf import reference_label
        self.assertEqual(reference_label({'id':'realization:x','reference':'act 17'}),'Акт № 17')
        self.assertEqual(reference_label({'id':'realization:x','reference':'upd2 23'}),'УПД № 23')
        self.assertEqual(reference_label({'id':'realization:x','reference':'act'}),'Акт')
        self.assertEqual(reference_label({'id':'realization:x','reference':'unknown 23'}),'unknown 23')
        self.assertEqual(reference_label({'id':'legacy:x','reference':'act 17'}),'act 17')
        self.assertEqual(reference_label({'id':'bank:x','reference':'act 17'}),'Банковская операция')
