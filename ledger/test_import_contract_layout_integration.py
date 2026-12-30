"""Cross-feature synthetic API acceptance; no real source file or documents."""
from uuid import uuid4
from django.test import TestCase, override_settings
from . import test_contract_layout_integration as helpers
from . import test_catalog_import as import_tests
from .test_catalog_source import OPT, csv_bytes, sample
from .test_catalog_import_xls import xls_bytes
from .models import CatalogSourceEntry, CatalogItem, Invoice, InvoiceLayoutSnapshot, Movement, Operation, DocumentSequence
from .print_layout import default_layout

@override_settings(WORKSPACES_ENABLED=False)
class ImportContractLayoutIntegration(TestCase):
    setUp=helpers.ContractLayoutIntegration.setUp
    login=helpers.ContractLayoutIntegration.login
    post=helpers.ContractLayoutIntegration.post
    upload=helpers.ContractLayoutIntegration.upload
    invoice=helpers.ContractLayoutIntegration.invoice
    pdf=helpers.ContractLayoutIntegration.pdf
    revision=helpers.ContractLayoutIntegration.revision
    state=helpers.ContractLayoutIntegration.state
    create_contract=helpers.ContractLayoutIntegration.create_contract
    preflight=helpers.ContractLayoutIntegration.preflight
    plan=helpers.ContractLayoutIntegration.plan
    request=import_tests.APITests.request
    go=import_tests.APITests.go

    def preview_import(self,raw,opts=OPT):
        return self.go(self.c,self.a,raw,opts,org=self.oa)

    def commit_import(self,raw,approved,opts=OPT,key=None):
        return self.request(self.c,self.a,raw,opts,org=self.oa,stage='commit',preview=approved,key=key)

    def promote(self,entry,rev=None,actor=True):
        self.oa.refresh_from_db()
        headers=dict(HTTP_ORIGIN='https://testserver',HTTP_X_CSRFTOKEN=self.csrf,HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        if actor:headers['HTTP_X_MINI_ACTOR']=str(self.a.pk)
        return self.c.post(self.base+'/catalog-import-pending',dict(entry=str(entry.pk),details=dict(name=entry.name,unit=entry.unit,code=entry.code,kind='goods',price=395000),complete=True,expected_revision=self.oa.revision if rev is None else rev),content_type='application/json',secure=True,**headers)

    def new_layout(self,rev=None,payload=None):
        return self.post('/print-layouts',dict(form='invoice',payload=payload or default_layout('invoice')),rev=rev)

    def test_import_promotion_contract_and_layout_invoice_snapshot(self):
        opts=dict(OPT,format='xls',encoding='',separator='')
        raw=xls_bytes();approved=self.preview_import(raw,opts)
        self.assertEqual(approved['new_count'],75)
        key=uuid4();r=self.commit_import(raw,approved,opts,key);self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(self.commit_import(raw,approved,opts,key).json(),r.json())
        self.assertEqual(CatalogSourceEntry.objects.count(),75)
        self.assertFalse(CatalogItem.objects.exists())
        self.assertEqual(self.c.get(self.base+'/catalog?active=1',secure=True).json()['count'],0)
        self.assertFalse(Invoice.objects.exists());self.assertFalse(Movement.objects.exists())
        entry=CatalogSourceEntry.objects.order_by('source_uuid').first()
        self.assertEqual(self.promote(entry,actor=False).status_code,401)
        self.assertEqual(self.promote(entry).status_code,201)
        items=self.c.get(self.base+'/catalog?active=1',secure=True).json()['rows']
        self.assertEqual(len(items),1);item=items[0]
        self.assertEqual(item['id'],str(CatalogItem.objects.get().pk))
        self.assertEqual((item['kind'],item['price']),('goods',395000))
        c=self.create_contract();self.assertTrue(c['preferred'])
        self.assets={kind:self.upload(kind).json()['asset'] for kind in ('stamp','signature')}
        payload=default_layout('invoice');payload['stamp']['w']-=1
        r=self.new_layout(payload=payload);self.assertEqual(r.status_code,201,r.content)
        from .models import PrintLayoutVersion
        self.layout=PrintLayoutVersion.objects.get(pk=r.json()['layout'])
        line={k:item[k] for k in ('name','unit','price','kind')};line['qty']=230
        body=self.invoice(None,contract=c['text'],contract_id=c['id'],print_assets=self.assets,lines=[line])
        choice=self.plan(body);result=self.post('/invoices',body|{'print_layout':choice})
        self.assertEqual(result.status_code,201,result.content)
        i=Invoice.objects.get(pk=result.json()['id']);self.assertEqual((i.contract,i.total),(c['text'],90850))
        self.assertEqual(InvoiceLayoutSnapshot.objects.get(assets__invoice=i).layout_id,self.layout.pk)
        self.assertIn(b'/Subtype /Image',self.pdf(str(i.pk)))
        self.assertEqual(CatalogSourceEntry.objects.filter(catalog_item__isnull=True).count(),74)
        self.assertFalse(Movement.objects.exists())

    def test_import_contract_layout_mutations_bind_shared_revision(self):
        raw=csv_bytes(sample(1));preview=self.preview_import(raw)
        contract=self.create_contract()
        before=self.state();r=self.commit_import(raw,preview);self.assertEqual(r.status_code,409,r.content);self.assertEqual(r.json()['error'],'revision_conflict');self.assertEqual(self.state(),before)
        preview=self.preview_import(raw);stale=preview['revision']
        self.assertEqual(self.commit_import(raw,preview).status_code,201)
        before=self.state()
        self.assertEqual(self.new_layout(rev=stale).status_code,409)
        self.assertEqual(self.post(f'/parties/{self.party.pk}/contracts',dict(contract=contract['id'],details=dict(number='99',date='2026-12-01',name='Изменение',archived=False,preferred=True)),rev=stale).status_code,409)
        self.assertEqual(self.state(),before)
        entry=CatalogSourceEntry.objects.get();rev=self.revision()
        self.assertEqual(self.new_layout().status_code,201)
        after=self.state();self.assertEqual(self.promote(entry,rev=rev).status_code,409);self.assertEqual(self.state(),after)
        self.assertFalse(CatalogItem.objects.exists())
        self.assertEqual(self.promote(entry).status_code,201)
        self.assertFalse(Invoice.objects.exists());self.assertFalse(Movement.objects.exists());self.assertFalse(DocumentSequence.objects.exists())
