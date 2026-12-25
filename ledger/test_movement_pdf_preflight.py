"""Regression: immutable movement text must be printable in reconciliation acts."""
from uuid import uuid4
from django.test import TestCase,Client
from django.utils import timezone
from .models import Party,Invoice,Movement,Operation,StatementDocument
from .tests import setup_org

class MovementPdfPreflight(TestCase):
    def setUp(self):
        self.owner,_,self.org,_=setup_org()
        self.party=Party.objects.create(organization=self.org,name="Покупатель")
        self.client=Client(enforce_csrf_checks=True)
        self.client.force_login(self.owner)
        self.client.get("/api/v1/session",secure=True)
        self.csrf=self.client.cookies["csrftoken"].value
        self.base=f"/api/v1/orgs/{self.org.id}"
        self.date=timezone.localdate().isoformat()
    def post(self,path,payload,revision,key=None):
        return self.client.post(self.base+path,dict(payload,expected_revision=revision),
            content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",
            HTTP_X_CSRFTOKEN=self.csrf,HTTP_IDEMPOTENCY_KEY=str(key or uuid4()))
    def movement(self,**changes):
        return dict(party=str(self.party.id),invoice=None,kind="sale",date=self.date,
            value=10000,contract="Договор 1",reference="Оплата № 1")|changes
    def verify_statement(self,revision,expected_end):
        r=self.client.get(self.base+f"/parties/{self.party.id}/statement",{"from":self.date,"to":self.date},secure=True)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["end"],expected_end)
        pdf=self.client.get(self.base+f"/parties/{self.party.id}/statement/pdf",{"from":self.date,"to":self.date,"revision":revision},secure=True)
        self.assertEqual(pdf.status_code,200,pdf.content)
        self.assertTrue(pdf.content.startswith(b"%PDF-"))
        r=self.post("/statement-documents",dict(document=None,party=str(self.party.id),number=None,date=self.date,
            **{"from":self.date,"to":self.date,"contract":""}),revision)
        self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(StatementDocument.objects.get(id=r.json()["id"]).data["end"],expected_end)
    def test_bad_linked_payment_reference_does_not_consume_revision_or_key(self):
        r=self.post("/invoices",dict(party=str(self.party.id),number=1,date=self.date,due=self.date,
            vat="none",contract="Договор 1",lines=[dict(name="Монтаж",unit="шт",qty=1000,price=10000)]),0)
        self.assertEqual(r.status_code,201,r.content)
        invoice=r.json()["id"]
        payload=self.movement(invoice=invoice,kind="pay",value=5000,reference="Оплата 门机")
        key=uuid4()
        rejected=self.post("/movements",payload,1,key)
        self.assertEqual(rejected.status_code,409,rejected.content)
        self.assertEqual(rejected.json()["error"],"unsupported_pdf_character")
        self.org.refresh_from_db()
        self.assertEqual(self.org.revision,1)
        self.assertFalse(Movement.objects.exists())
        self.assertFalse(Operation.objects.filter(key=key).exists())
        row=self.client.get(self.base+"/invoices/"+invoice,secure=True).json()
        self.assertEqual((row["paid"],row["due"]),(0,10000))
        valid=payload|{"reference":"Оплата № 1"}
        ok=self.post("/movements",valid,1,key)
        self.assertEqual(ok.status_code,201,ok.content)
        self.assertEqual(self.post("/movements",valid,1,key).status_code,200)
        self.assertEqual(Movement.objects.count(),1)
        self.assertTrue(Invoice.objects.filter(id=invoice).exists())
        row=self.client.get(self.base+"/invoices/"+invoice,secure=True).json()
        self.assertEqual((row["paid"],row["due"]),(5000,5000))
        self.verify_statement(2,-5000)
    def test_bad_unlinked_contract_does_not_block_reconciliations(self):
        payload=self.movement(contract="Договор 门机")
        rejected=self.post("/movements",payload,0)
        self.assertEqual(rejected.status_code,409,rejected.content)
        self.assertEqual(rejected.json()["error"],"unsupported_pdf_character")
        self.assertFalse(Movement.objects.exists())
        self.assertFalse(Operation.objects.exists())
        self.org.refresh_from_db();self.assertEqual(self.org.revision,0)
        self.assertEqual(self.post("/movements",payload|{"contract":"Договор № 2"},0).status_code,201)
        self.verify_statement(1,10000)
    def test_existing_invoice_supported_alt_font_contract_stays_payable(self):
        contract="Договор ₿"
        r=self.post("/invoices",dict(party=str(self.party.id),number=1,date=self.date,due=self.date,
            vat="none",contract=contract,lines=[dict(name="Монтаж",unit="шт",qty=1000,price=10000)]),0)
        self.assertEqual(r.status_code,201,r.content)
        invoice=r.json()["id"]
        ok=self.post("/movements",self.movement(invoice=invoice,contract=contract,kind="pay",
            value=5000,reference="Оплата ₿"),1)
        self.assertEqual(ok.status_code,201,ok.content)
        self.assertEqual(Movement.objects.get().contract,contract)
        self.assertEqual(Movement.objects.get().reference,"Оплата ₿")
        r=self.client.get(self.base+"/invoices/"+invoice,secure=True)
        self.assertEqual((r.json()["paid"],r.json()["due"]),(5000,5000))
        pdf=self.client.get(self.base+f"/parties/{self.party.id}/statement/pdf",
            {"from":self.date,"to":self.date,"contract":contract,"revision":2},secure=True)
        self.assertEqual(pdf.status_code,200,pdf.content)
        self.assertTrue(pdf.content.startswith(b"%PDF-"))
        self.verify_statement(2,-5000)
    def test_existing_legacy_unprintable_contract_never_blocks_payment(self):
        from .models import InvoiceSnapshot
        from .records import read_snapshot
        # Existing issued records from an older/imported backup may contain
        # text the current renderers cannot display. Never rewrite them.
        legacy=Invoice.objects.create(organization=self.org,party=self.party,buyer_name=self.party.name,
            number=1,year=int(self.date[:4]),date=self.date,due=self.date,contract="Договор 门机",
            vat="none",total=10000,vat_total=0,status="issued")
        seller,buyer,demo=read_snapshot(self.org,self.party)
        InvoiceSnapshot.objects.create(invoice=legacy,seller=seller,buyer=buyer,demo=demo)
        r=self.post("/movements",self.movement(invoice=str(legacy.id),contract=legacy.contract,
            kind="pay",value=5000),0)
        self.assertEqual(r.status_code,201,r.content)
        legacy.refresh_from_db()
        self.assertEqual(legacy.contract,"Договор 门机")
        self.assertEqual(Movement.objects.get().contract,legacy.contract)
        row=self.client.get(self.base+"/invoices/"+str(legacy.id),secure=True).json()
        self.assertEqual((row["paid"],row["due"]),(5000,5000))
        pdf=self.client.get(self.base+f"/parties/{self.party.id}/statement/pdf",
            {"from":self.date,"to":self.date,"revision":1},secure=True)
        self.assertEqual((pdf.status_code,pdf.json()["error"]),(409,"unsupported_pdf_character"))
