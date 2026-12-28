from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase, Client
from django.utils import timezone
from .tests import setup_org
from .models import (
    Organization, OrganizationProfile, Party, PartyDetails, Invoice,
    RealizationDocument, RealizationPaper, Operation, Movement,
)
from .test_stamp_assets import acct, number


class RealizationIdentity(TestCase):
    def setUp(self):
        self.a, self.b, self.oa, self.ob = setup_org()
        weights = [2,4,10,3,5,9,4,6,8]
        bic = "123456789"
        self.seller = OrganizationProfile.objects.get(organization=self.oa)
        self.seller.demo = False
        self.seller.data.update(
            name="Синтетический поставщик А", inn=number("123456789", weights),
            kpp="123456789", address="Тестовый адрес продавца", bank="Синтетический банк",
            bic=bic, acc=acct(bic, "1234567890123456789"),
            corr=acct(bic, "1234567890123456789", True))
        self.seller.save()
        self.pa = Party.objects.create(organization=self.oa, name="Синтетический покупатель А")
        self.buyer = dict(name=self.pa.name, inn=number("987654321", weights), kpp="987654321",
                          address="Тестовый адрес покупателя", phone="", email="", contract="")
        PartyDetails.objects.create(party=self.pa, data=self.buyer)
        self.other_buyer = self.buyer | {
            "inn": number("987654320", weights), "name": "Синтетический покупатель Б",
        }
        self.other_seller = self.seller.data | {
            "inn": number("123456780", weights), "name": "Синтетический поставщик Б",
        }
        self.c = Client(enforce_csrf_checks=True)
        self.c.force_login(self.a)
        self.c.get("/api/v1/session", secure=True)
        self.base = f"/api/v1/orgs/{self.oa.pk}"
        self.today = timezone.localdate().isoformat()
        self.line = dict(name="Монтаж",unit="усл",qty=230,price=395000)

    def rev(self):
        return Organization.objects.get(pk=self.oa.pk).revision

    def post(self, path, payload, key=None, rev=None):
        return self.c.post(self.base + path, dict(expected_revision=self.rev() if rev is None else rev, **payload),
            content_type="application/json", secure=True, HTTP_ORIGIN="https://testserver",
            HTTP_X_CSRFTOKEN=self.c.cookies["csrftoken"].value, HTTP_IDEMPOTENCY_KEY=str(key or uuid4()))

    def set_buyer(self, details):
        r = self.post("/buyers", {"party":str(self.pa.pk), "details":details})
        self.assertEqual(r.status_code,201,r.content)

    def set_seller(self, details):
        r = self.post("/profile", {"profile":details,"demo":False})
        self.assertEqual(r.status_code,201,r.content)

    def make_invoice(self):
        r=self.post("/invoices",dict(party=str(self.pa.pk),number=None,date=self.today,due=self.today,
                                   vat="none",contract="Договор 1",lines=[self.line]))
        self.assertEqual(r.status_code,201,r.content)
        return r.json()["id"]

    def make_draft(self, invoice, kind="act"):
        d=dict(party=str(self.pa.pk),invoice=invoice,kind=kind,date=self.today,event_date=self.today,
               number=None,contract="Договор 1",vat="none",
               lines=[self.line|{"kind":"service" if kind=="act" else "goods"}],
               seller_position="Директор",seller_name="Подписант А",
               buyer_position="Директор",buyer_name="Подписант Б")
        if kind=="upd2":
            d["transfer"]=dict(consignor="Тестовый отправитель",consignor_address="Адрес 1",
                consignee="Тестовый получатель",consignee_address="Адрес 2",transport="",
                other_transfer="",received_date=None,other_receipt="",seller_responsible_position="Директор",
                seller_responsible_name="Подписант А",buyer_responsible_position="Директор",
                buyer_responsible_name="Подписант Б")
        r=self.post("/realizations",{"draft":None,"document":d})
        self.assertEqual(r.status_code,201,r.content)
        return r.json()["id"]

    def assert_rejected_unchanged(self, draft, route):
        original=RealizationDocument.objects.get(pk=draft)
        before=(original.status,original.number,original.finalized_at,original.data)
        rev=self.rev(); ops=Operation.objects.count(); papers=RealizationPaper.objects.count()
        key=uuid4()
        request={"draft":draft} if route=="prepare" else {"document":draft}
        r=self.post("/realizations/"+route,request,rev=rev,key=key)
        self.assertEqual(r.status_code,409,r.content)
        self.assertEqual(r.json()["error"],"invoice_party_identity_mismatch")
        self.assertEqual(self.rev(),rev)
        self.assertEqual(Operation.objects.count(),ops)
        self.assertFalse(Operation.objects.filter(key=key).exists())
        self.assertEqual(RealizationPaper.objects.count(),papers)
        original.refresh_from_db()
        self.assertEqual((original.status,original.number,original.finalized_at,original.data),before)
        self.assertEqual(Movement.objects.count(),0)

    def test_buyer_changed_before_and_after_draft(self):
        invoice=self.make_invoice()
        invoice_after=self.make_invoice()  # A separate full link, same original identity.
        d_before=self.make_draft(invoice)
        self.set_buyer(self.other_buyer)
        d_after=self.make_draft(invoice_after)
        for draft in (d_before,d_after):
            for route in ("prepare","paper"):
                self.assert_rejected_unchanged(draft,route)
        for source in (invoice,invoice_after):
            self.assertEqual(Invoice.objects.get(pk=source).snapshot.buyer["inn"],self.buyer["inn"])

    def test_seller_changed_before_preparation_upd(self):
        invoice=self.make_invoice()
        draft=self.make_draft(invoice,"upd2")
        self.set_seller(self.other_seller)
        self.assert_rejected_unchanged(draft,"prepare")
        self.assert_rejected_unchanged(draft,"paper")

    def test_preexisting_unknown_buyer_enrichment_requires_exact_name(self):
        self.set_buyer(self.buyer|{"inn":""})
        invoice=self.make_invoice(); draft=self.make_draft(invoice)
        self.set_buyer(self.other_buyer)
        self.assert_rejected_unchanged(draft,"paper")
        self.set_buyer(self.buyer)
        r=self.post("/realizations/paper",{"document":draft})
        self.assertEqual(r.status_code,201,r.content)

    def test_known_identity_changes_and_historical_pdf_unchanged(self):
        invoice=self.make_invoice(); draft=self.make_draft(invoice)
        changed_buyer=self.buyer|{"name":"Уточнённое название покупателя","address":"Новый адрес покупателя","kpp":"111111111"}
        changed_seller=self.seller.data|{"name":"Уточнённое название продавца","address":"Новый адрес продавца","kpp":"222222222"}
        self.set_buyer(changed_buyer); self.set_seller(changed_seller)
        r=self.post("/realizations/prepare",{"draft":draft})
        self.assertEqual(r.status_code,201,r.content)
        d=RealizationDocument.objects.get(pk=draft).data
        self.assertEqual(d["buyer"]["name"],changed_buyer["name"])
        self.assertEqual(d["seller"]["name"],changed_seller["name"])
        r=self.post("/invoices/void",{"invoice":invoice})
        self.assertEqual(r.status_code,201,r.content)
        # Frozen identity is compared with the source snapshot even when the
        # source is void and the live master data changes again.
        self.set_buyer(self.other_buyer); self.set_seller(self.other_seller)
        r=self.post("/realizations/paper",{"document":draft})
        self.assertEqual(r.status_code,201,r.content)
        path=self.base+"/realizations/"+draft+"/paper"
        p=self.c.get(path,{"revision":self.rev()},secure=True)
        self.assertEqual(p.status_code,200,p.content[:120])
        self.assertTrue(p.content.startswith(b"%PDF"))
        self.set_buyer(self.buyer)
        q=self.c.get(path,{"revision":self.rev()},secure=True)
        self.assertEqual(q.status_code,200,q.content[:120]);self.assertEqual(q.content,p.content)
        self.assertEqual(RealizationDocument.objects.get(pk=draft).data,d)

    def test_preexisting_mismatch_does_not_reserve_new_paper(self):
        invoice=self.make_invoice(); draft=self.make_draft(invoice)
        self.set_buyer(self.other_buyer)
        # Simulate a pre-fix prepared but not yet paper-reserved record,
        # without touching immutable database triggers.
        with patch("ledger.realization.require_link_identity",return_value=None,create=True):
            r=self.post("/realizations/prepare",{"draft":draft})
        self.assertEqual(r.status_code,201,r.content)
        self.assert_rejected_unchanged(draft,"paper")
        r=self.c.get(self.base+"/realizations/"+draft+"/preview",{"revision":self.rev()},secure=True)
        self.assertEqual(r.status_code,200,r.content[:120])


    def test_identity_validation_rejects_malformed_snapshot_or_demo(self):
        from .realization import require_link_identity
        from .finance import Reject
        original=SimpleNamespace(seller=self.seller.data,buyer=self.buyer,demo=False)
        valid=SimpleNamespace(snapshot=original)
        cases=[
            (SimpleNamespace(),self.seller.data,self.buyer,False),
            (SimpleNamespace(snapshot=SimpleNamespace(seller=[],buyer=self.buyer,demo=False)),self.seller.data,self.buyer,False),
            (SimpleNamespace(snapshot=SimpleNamespace(seller=self.seller.data|{"inn":""},buyer=self.buyer,demo=False)),self.seller.data,self.buyer,False),
            (SimpleNamespace(snapshot=SimpleNamespace(seller=self.seller.data,buyer=self.buyer|{"inn":"123"},demo=False)),self.seller.data,self.buyer,False),
            (SimpleNamespace(snapshot=SimpleNamespace(seller=self.seller.data,buyer=self.buyer,demo="False")),self.seller.data,self.buyer,False),
            (valid,self.seller.data,self.buyer,"False"),
            (valid,self.seller.data,self.buyer,True),
            (valid,self.seller.data,None,False),
            (valid,self.seller.data,self.buyer|{"inn":[]},False),
            (valid,self.seller.data,self.buyer|{"inn":""},False),
            (valid,self.seller.data,self.buyer|{"name":""},False),
        ]
        for n,args in enumerate(cases):
            with self.subTest(case=n):
                with self.assertRaises(Reject) as e:
                    require_link_identity(*args)
                self.assertEqual((e.exception.status,e.exception.error),(409,"invoice_party_identity_mismatch"))


    def test_missing_and_malformed_source_snapshot_rejected_over_http(self):
        from .models import InvoiceSnapshot
        invoice=self.make_invoice(); draft=self.make_draft(invoice)
        snap=InvoiceSnapshot.objects.get(invoice_id=invoice)
        original_seller,original_buyer,original_demo=snap.seller,snap.buyer,snap.demo
        # Synthetic legacy state, never modify a user's immutable record.
        snap.delete()
        self.assert_rejected_unchanged(draft,"prepare")
        self.assert_rejected_unchanged(draft,"paper")
        InvoiceSnapshot.objects.create(invoice_id=invoice,
            seller=original_seller,buyer=original_buyer|{"inn":None},demo=original_demo)
        self.assert_rejected_unchanged(draft,"prepare")
        self.assert_rejected_unchanged(draft,"paper")

