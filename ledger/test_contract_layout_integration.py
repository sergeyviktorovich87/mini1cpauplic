"""Synthetic cross-feature regression: directory identities are transient, print data frozen."""
from uuid import uuid4
from django.test import TestCase
from django.utils import timezone
from .test_stamp_assets import StampAssetsTest
from .models import (Invoice, InvoiceDraft, InvoiceLayoutSnapshot, PartyContract,
                     Party, Operation, DocumentSequence, Movement, RealizationDocument)
from .print_layout import reset_version

class ContractLayoutIntegration(TestCase):
    setUp=StampAssetsTest.setUp
    login=StampAssetsTest.login
    post=StampAssetsTest.post
    upload=StampAssetsTest.upload
    invoice=StampAssetsTest.invoice
    pdf=StampAssetsTest.pdf

    def revision(self):
        self.oa.refresh_from_db();return self.oa.revision

    def state(self):
        return (self.revision(), Invoice.objects.count(), InvoiceDraft.objects.count(),
                Operation.objects.count(), list(DocumentSequence.objects.order_by('pk').values()),
                InvoiceLayoutSnapshot.objects.count(), Movement.objects.count())

    def create_contract(self,number='12',name='Обслуживание'):
        response=self.post(f'/parties/{self.party.pk}/contracts',{'contract':None,'details':dict(number=number,date='2026-12-01',name=name,archived=False,preferred=True)})
        self.assertEqual(response.status_code,201,response.content);return response.json()

    def archive(self,contract):
        response=self.post(f'/parties/{self.party.pk}/contracts',{'contract':contract['id'],'details':dict(number=contract['number'],date=contract['date'],name='Архив',archived=True,preferred=False)})
        self.assertEqual(response.status_code,201,response.content)

    def sample(self,kind='service',**kw):
        return self.invoice(None,lines=[dict(name='Монтаж' if kind=='service' else 'Товар',unit='шт',qty=230,price=395000,kind=kind)],**kw)

    def prepare_layout(self):
        self.assets={kind:self.upload(kind).json()['asset'] for kind in ('stamp','signature')}
        self.layout=reset_version(self.oa,self.a,'invoice')

    def preflight(self,body,draft=None,rev=None):
        return self.post('/print-layouts/document-preflight',dict(form='invoice',layout=str(self.layout.pk),invoice=body,draft=draft),rev=rev)

    def plan(self,body,draft=None):
        before=self.state();r=self.preflight(body,draft);self.assertEqual(r.status_code,200,r.content);self.assertEqual(self.state(),before)
        return {k:r.json()[k] for k in ('layout','token','extra_page')}

    def linked(self,invoice_id,contract,kind):
        i=Invoice.objects.get(pk=invoice_id)
        today=timezone.localdate().isoformat()
        d=dict(party=str(self.party.pk),invoice=invoice_id,kind=kind,date=today,event_date=today,number=None,contract=contract,vat='none',lines=[dict(name='Монтаж' if kind=='act' else 'Товар',unit='шт',qty=230,price=395000,kind='service' if kind=='act' else 'goods')],seller_position='Директор',seller_name='Иванов И.И.',buyer_position='Директор',buyer_name='Петров П.П.')
        if kind=='upd2':d['transfer']=dict(consignor='Поставщик',consignor_address='Адрес поставщика',consignee='Покупатель',consignee_address='Адрес покупателя',transport='',other_transfer='',received_date=None,other_receipt='',seller_responsible_position='Директор',seller_responsible_name='Иванов И.И.',buyer_responsible_position='Директор',buyer_responsible_name='Петров П.П.')
        r=self.post('/realizations',dict(draft=None,document=d|{'contract':'Иное основание'}));self.assertEqual(r.status_code,409,r.content)
        r=self.post('/realizations',dict(draft=None,document=d));self.assertEqual(r.status_code,201,r.content)
        doc=RealizationDocument.objects.get(pk=r.json()['id']);self.assertEqual(doc.data['contract'],i.contract);self.assertEqual(doc.data['contract'],contract)
        self.assertNotIn('contract_id',doc.data)

    def test_preferred_contract_and_graphics_issue_preview_cancel_retry_and_linked_act(self):
        self.prepare_layout();c=self.create_contract();self.assertTrue(c['preferred'])
        body=self.sample(contract=c['text'],contract_id=c['id'],print_assets=self.assets)
        before=self.state()
        self.assertEqual(self.preflight(body|{'contract':'Иное основание'}).status_code,409)
        different=Party.objects.create(organization=self.oa,name='Другой покупатель')
        self.assertEqual(self.preflight(body|{'party':str(different.pk)}).status_code,404)
        self.assertEqual(self.preflight(body,rev=self.revision()-1).status_code,409)
        choice=self.plan(body);self.assertEqual(self.state(),before) # cancelling after preview does not reserve anything
        self.assertEqual(self.post('/invoices',body|{'print_layout':choice|{'token':'0'*64}}).status_code,409)
        self.assertEqual(self.state(),before)
        key=uuid4();rev=self.revision();payload=body|{'print_layout':choice}
        result=self.post('/invoices',payload,key=key,rev=rev);self.assertEqual(result.status_code,201,result.content)
        replay=self.post('/invoices',payload,key=key,rev=rev);self.assertEqual(replay.status_code,200);self.assertEqual(result.json(),replay.json())
        self.assertEqual(Invoice.objects.count(),1);i=result.json()['id'];inv=Invoice.objects.get(pk=i);self.assertEqual(inv.contract,c['text']);self.assertEqual(inv.total,90850)
        self.assertEqual(InvoiceLayoutSnapshot.objects.get(assets__invoice_id=i).layout_id,self.layout.pk)
        pdf=self.pdf(i);self.assertIn(b'/Subtype /Image',pdf)
        self.archive(c);self.assertEqual(self.pdf(i),pdf);self.assertEqual(self.preflight(body).status_code,404)
        self.linked(i,c['text'],'act');self.assertFalse(Movement.objects.exists())

    def test_frozen_saved_draft_after_archive_and_linked_upd(self):
        self.prepare_layout();c=self.create_contract();body=self.sample('goods',contract=c['text'],contract_id=c['id'],print_assets=self.assets)
        saved=self.post('/drafts',{'draft':None,'invoice':body});self.assertEqual(saved.status_code,201,saved.content)
        d=InvoiceDraft.objects.get(pk=saved.json()['id']);self.assertEqual(d.data['contract'],c['text']);self.assertNotIn('contract_id',d.data);self.assertNotIn('print_layout',d.data)
        self.archive(c);choice=self.plan(d.data,str(d.pk));r=self.post('/drafts/issue',dict(draft=str(d.pk),print_layout=choice));self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(Invoice.objects.get(pk=r.json()['id']).contract,c['text']);self.linked(r.json()['id'],c['text'],'upd2');self.assertFalse(Movement.objects.exists())

    def test_edited_draft_contract_and_graphics_preflight_are_atomic(self):
        self.prepare_layout();old=self.create_contract();new=self.create_contract('27','Монтаж')
        body=self.sample(contract=old['text'],contract_id=old['id'],print_assets=self.assets)
        d=self.post('/drafts',dict(draft=None,invoice=body));self.assertEqual(d.status_code,201,d.content)
        draft=InvoiceDraft.objects.get(pk=d.json()['id']);frozen=dict(draft.data)
        edited=frozen|{'contract':new['text'],'contract_id':new['id']}
        choice=self.plan(edited,str(draft.pk));before=self.state()
        wrong=self.post('/drafts/issue',dict(draft=str(draft.pk),invoice=edited,print_layout=choice|{'token':'0'*64}));self.assertEqual(wrong.status_code,409,wrong.content)
        draft.refresh_from_db();self.assertEqual(draft.data,frozen);self.assertEqual(self.state(),before)
        r=self.post('/drafts/issue',dict(draft=str(draft.pk),invoice=edited,print_layout=choice));self.assertEqual(r.status_code,201,r.content)
        draft.refresh_from_db();self.assertEqual(draft.data['contract'],new['text']);self.assertNotIn('contract_id',draft.data);self.assertNotIn('print_layout',draft.data)
        inv=Invoice.objects.get(pk=r.json()['id']);self.assertEqual(inv.contract,new['text']);self.assertTrue(InvoiceLayoutSnapshot.objects.filter(assets__invoice=inv).exists())
