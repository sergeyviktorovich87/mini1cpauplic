from uuid import uuid4
from django.test import TestCase, Client
from django.utils import timezone
from .tests import setup_org
from .models import Party, Invoice, InvoiceDraft, DocumentSequence, Operation, StatementDocument, Movement

class PdfPreflight(TestCase):
    def setUp(self):
        self.a,_,self.org,_=setup_org(); self.party=Party.objects.create(organization=self.org,name='Покупатель')
        self.client=Client(enforce_csrf_checks=True); self.client.force_login(self.a)
        self.client.get('/api/v1/session',secure=True); self.csrf=self.client.cookies['csrftoken'].value
        self.base=f'/api/v1/orgs/{self.org.id}'; self.date=timezone.localdate().isoformat()
    def post(self,path,data,rev):
        return self.client.post(self.base+path,dict(data,expected_revision=rev),content_type='application/json',secure=True,HTTP_ORIGIN='https://testserver',HTTP_X_CSRFTOKEN=self.csrf,HTTP_IDEMPOTENCY_KEY=str(uuid4()))
    def inv(self,name):
        return {'party':str(self.party.id),'number':None,'date':self.date,'due':self.date,'vat':'none','contract':'','lines':[{'name':name,'unit':'шт','qty':1000,'price':10000}]}
    def act(self,**changes):
        return {'document':None,'party':str(self.party.id),'number':None,'date':self.date,'from':self.date,'to':self.date,'contract':''}|changes
    def reject(self,r):
        self.assertEqual(r.status_code,409); self.assertEqual(r.json()['error'],'unsupported_pdf_character')
    def test_bad_invoice_does_not_issue_or_consume_number(self):
        self.reject(self.post('/invoices',self.inv('Контроллер 门机'),0)); self.org.refresh_from_db()
        self.assertEqual(self.org.revision,0); self.assertFalse(Invoice.objects.exists()); self.assertFalse(DocumentSequence.objects.exists()); self.assertFalse(Operation.objects.exists())
        ok=self.post('/invoices',self.inv('Контроллер двери'),0); self.assertEqual(ok.status_code,201)
        self.assertEqual(Invoice.objects.get().number,1)
        pdf=self.client.get(self.base+'/invoices/'+ok.json()['id']+'/pdf',{'revision':1},secure=True)
        self.assertEqual(pdf.status_code,200); self.assertTrue(pdf.content.startswith(b'%PDF-'))
    def test_draft_remains_editable(self):
        d=self.post('/drafts',{'draft':None,'invoice':self.inv('Работа 😀')},0); self.assertEqual(d.status_code,201); key=d.json()['id']
        self.reject(self.post('/drafts/issue',{'draft':key},1)); self.org.refresh_from_db(); self.assertEqual(self.org.revision,1)
        self.assertIsNone(InvoiceDraft.objects.get(id=key).issued_invoice_id); self.assertFalse(Invoice.objects.exists())
        self.assertEqual(self.post('/drafts',{'draft':key,'invoice':self.inv('Работа')},1).status_code,201)
        self.assertEqual(self.post('/drafts/issue',{'draft':key},2).status_code,201)
    def test_statement_reject_preserves_saved_data(self):
        d=self.post('/statement-documents',self.act(),0); self.assertEqual(d.status_code,201); doc=d.json()['id']; before=StatementDocument.objects.get(id=doc).data
        Movement.objects.create(party=self.party,kind='sale',date=self.date,value=20000,reference='门机')
        self.reject(self.post('/statement-documents',self.act(document=doc,number=1),1))
        self.org.refresh_from_db();self.assertEqual(self.org.revision,1);self.assertEqual(StatementDocument.objects.get(id=doc).data,before)
        self.assertEqual(self.client.get(self.base+'/statement-documents/'+doc+'/pdf',{'revision':1},secure=True).status_code,200)
    def test_party_name_pdf_check(self):
        self.party.name='门机'; self.party.save()
        self.reject(self.post('/invoices',self.inv('Работа'),0)); self.reject(self.post('/statement-documents',self.act(),0))
