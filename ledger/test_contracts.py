from uuid import uuid4
from django.test import TestCase,Client,RequestFactory
from django.db import IntegrityError,transaction
from django.contrib.sessions.models import Session
from .tests import setup_org
from .models import Party,PartyContract,PartyDetails,Membership,Invoice,InvoiceDraft,Movement,RealizationDocument
from .contracts import directory

class Contracts(TestCase):
    def setUp(self):
        self.a,self.b,self.oa,self.ob=setup_org()
        self.pa=Party.objects.create(organization=self.oa,name="A buyer")
        self.pa2=Party.objects.create(organization=self.oa,name="A other")
        self.pb=Party.objects.create(organization=self.ob,name="B buyer")
        PartyDetails.objects.create(party=self.pa,data={"name":self.pa.name,"inn":"","kpp":"","address":"","phone":"","email":"","contract":"Old free text"})
        self.c=Client(enforce_csrf_checks=True)
        self.c.force_login(self.a);self.c.get("/api/v1/session",secure=True)
        self.csrf=self.c.cookies["csrftoken"].value
        self.base=f"/api/v1/orgs/{self.oa.id}"
        self.path=f"/parties/{self.pa.id}/contracts"

    def post(self,path,data,key=None):
        return self.c.post(self.base+path,data,content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",
            HTTP_X_CSRFTOKEN=self.csrf,HTTP_IDEMPOTENCY_KEY=str(key or uuid4()),HTTP_X_MINI_ACTOR=str(self.a.pk))
    def rev(self):
        self.oa.refresh_from_db();return self.oa.revision
    def details(self,**changes):
        return dict(number="12",date="2026-12-01",name="Service",archived=False,preferred=False)|changes
    def save(self,ident=None,**changes):
        return self.post(self.path,dict(expected_revision=self.rev(),contract=ident,details=self.details(**changes)))
    def get(self,path=None,**query):
        return self.c.get(self.base+(path or self.path),query,secure=True)
    def inv(self,**changes):
        return dict(party=str(self.pa.pk),number=None,date="2026-12-22",due="2026-12-29",vat="none",
            contract="Manual",lines=[dict(name="Service",unit="pc",qty=1000,price=100)])|changes

    def test_scoped_directory_and_preferred(self):
        one=self.save(preferred=True)
        self.assertEqual(one.status_code,201,one.content)
        a=one.json();other=self.save(number="27",preferred=True)
        self.assertEqual(other.status_code,201,other.content); b=other.json()
        self.assertEqual(PartyContract.objects.filter(preferred=True).count(),1)
        self.assertFalse(PartyContract.objects.get(pk=a["id"]).preferred)
        self.assertEqual(self.get().json()["rows"][0]["id"],b["id"])
        self.assertEqual(self.save(number="27",name="SERVICE").status_code,409)
        self.assertEqual(self.save(b["id"],number="27",archived=True,preferred=True).status_code,400)
        self.assertEqual(self.save(b["id"],number="27",archived=True).status_code,201)
        self.assertEqual(self.get(active="1").json()["count"],1)
        self.assertEqual(self.get().json()["count"],2)
        self.assertEqual(self.save(b["id"],number="27").status_code,201)
        self.assertEqual(self.get(active="1").json()["count"],2)
        self.assertEqual(PartyDetails.objects.get(party=self.pa).data["contract"],"Old free text")

    def test_permissions_revision_and_replay(self):
        key=uuid4();payload=dict(expected_revision=0,contract=None,details=self.details())
        r=self.post(self.path,payload,key);self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(self.post(self.path,payload,key).json(),r.json())
        self.assertEqual(self.post(self.path,payload).status_code,409)
        other=f"/parties/{self.pa2.id}/contracts"
        self.assertEqual(self.post(other,payload,key).status_code,409)
        bad=dict(expected_revision=self.rev(),contract=r.json()["id"],details=self.details())
        self.assertEqual(self.post(other,bad).status_code,404)
        self.assertEqual(self.get(f"/parties/{self.pb.id}/contracts").status_code,404)
        Membership.objects.filter(organization=self.oa,user=self.a).update(role="viewer")
        self.assertEqual(self.get().status_code,200)
        self.assertEqual(self.post(self.path,bad).status_code,403)
        self.assertEqual(self.post(self.path,payload,key).status_code,403)
        Membership.objects.filter(organization=self.oa,user=self.a).update(role="editor")
        self.assertEqual(self.post(self.path,bad).status_code,201)
        Membership.objects.filter(organization=self.oa,user=self.a).delete()
        self.assertEqual(self.get().status_code,404)
        self.assertEqual(self.post(self.path,payload,key).status_code,404)

    def test_revoked_session_and_input_rejection(self):
        d=dict(expected_revision=0,contract=None,details=self.details())
        q=RequestFactory().post(self.base+self.path,d,content_type="application/json",secure=True,
            HTTP_IDEMPOTENCY_KEY=str(uuid4()),HTTP_X_MINI_ACTOR=str(self.a.pk))
        q.user=self.a;q.session=self.c.session;q.session.get("_auth_user_id")
        Session.objects.filter(session_key=q.session.session_key).delete()
        self.assertEqual(directory(q,self.oa.pk,self.pa.pk).status_code,401)
        self.c.force_login(self.a)
        self.assertEqual(self.save(number="N"*60,name="Z"*140).status_code,400)
        self.assertEqual(self.save(date="2026-02-31").status_code,400)
        self.assertEqual(self.save(preferred=1).status_code,400)
        self.pa.archived=True;self.pa.save(update_fields=["archived"])
        self.assertEqual(self.save().status_code,404)

    def test_frozen_text_and_explicit_selection(self):
        c=self.save().json(); ident=c["id"]; snapshot=c["text"]
        self.assertEqual(self.post("/invoices",self.inv(contract="wrong",contract_id=ident,expected_revision=self.rev())).status_code,409)
        self.assertEqual(self.post("/invoices",self.inv(party=str(self.pa2.pk),contract=snapshot,contract_id=ident,expected_revision=self.rev())).status_code,404)
        foreign=PartyContract.objects.create(party=self.pb,number="7",date="2026-12-01",name="Foreign")
        self.assertEqual(self.post("/invoices",self.inv(contract=snapshot,contract_id=str(foreign.pk),expected_revision=self.rev())).status_code,404)
        d=self.post("/drafts",dict(expected_revision=self.rev(),draft=None,invoice=self.inv(contract=snapshot,contract_id=ident)))
        self.assertEqual(d.status_code,201,d.content)
        old=InvoiceDraft.objects.get(pk=d.json()["id"]);self.assertEqual(old.data["contract"],snapshot);self.assertNotIn("contract_id",old.data)
        self.assertEqual(self.save(ident,name="Renamed",archived=True).status_code,201)
        self.assertEqual(self.post("/invoices",self.inv(contract=snapshot,contract_id=ident,expected_revision=self.rev())).status_code,404)
        issued=self.post("/drafts/issue",dict(expected_revision=self.rev(),draft=str(old.pk)))
        self.assertEqual(issued.status_code,201,issued.content)
        inv=Invoice.objects.get(pk=issued.json()["id"]);self.assertEqual(inv.contract,snapshot)
        manual=self.post("/invoices",self.inv(expected_revision=self.rev(),contract="Old free text"))
        self.assertEqual(manual.status_code,201,manual.content)
        self.assertEqual(Invoice.objects.get(pk=manual.json()["id"]).contract,"Old free text")
        from reportlab import rl_config
        from unittest.mock import patch
        with patch.object(rl_config,"invariant",True):
            pdfpath=f"/invoices/{inv.id}/pdf"
            response=self.get(pdfpath,revision=self.rev())
            self.assertEqual(response.status_code,200)
            before=response.content
            self.assertEqual(self.save(ident,name="Another",archived=False).status_code,201)
            self.assertEqual(self.get(pdfpath,revision=self.rev()).content,before)
        inv.refresh_from_db();self.assertEqual(inv.contract,snapshot)
        # Existing invoice-linked realization contract lock must ignore directory.
        document=dict(party=str(self.pa.pk),invoice=str(inv.pk),kind="act",date="2026-12-22",
            event_date="2026-12-22",number=None,contract=snapshot,vat="none",
            lines=[dict(name="Service",unit="pc",qty=1000,price=100,kind="service")],
            seller_position="Director",seller_name="Seller",buyer_position="Director",buyer_name="Buyer")
        result=self.post("/realizations",dict(expected_revision=self.rev(),draft=None,document=document|{"contract":"Another"}))
        self.assertEqual(result.status_code,409,result.content)
        result=self.post("/realizations",dict(expected_revision=self.rev(),draft=None,document=document))
        self.assertEqual(result.status_code,201,result.content)
        self.assertEqual(RealizationDocument.objects.get(pk=result.json()["id"]).data["contract"],snapshot)
        self.assertFalse(Movement.objects.exists())

    def test_db_constraints(self):
        c=self.save(preferred=True).json()
        with self.assertRaises(IntegrityError),transaction.atomic():
            PartyContract.objects.create(party=self.pa,number="2",date="2026-12-01",name="Other",preferred=True)
        with self.assertRaises(IntegrityError),transaction.atomic():
            PartyContract.objects.filter(pk=c["id"]).update(archived=True)
        with self.assertRaises(IntegrityError),transaction.atomic():
            PartyContract.objects.filter(pk=c["id"]).update(party=self.pa2)
