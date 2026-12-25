from django.test import TestCase,Client
from uuid import uuid4
from .tests import setup_org
from .models import OrganizationProfile,Party,PartyDetails,CatalogItem,Invoice,InvoiceDraft,InvoiceSnapshot,Membership,Movement
from .records import valid_inn,account_valid

class Records(TestCase):
    def setUp(self):
        self.a,self.b,self.oa,self.ob=setup_org()
        self.pa=Party.objects.create(organization=self.oa,name="A buyer")
        self.pb=Party.objects.create(organization=self.ob,name="B buyer")
        self.c=Client(enforce_csrf_checks=True)
        self.c.force_login(self.a);self.c.get("/api/v1/session",secure=True)
        self.csrf=self.c.cookies["csrftoken"].value
        self.base=f"/api/v1/orgs/{self.oa.id}"
    def post(self,path,data,key=None):
        return self.c.post(self.base+path,data,content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=self.csrf,HTTP_IDEMPOTENCY_KEY=str(key or uuid4()))
    def profile(self,**changes):
        return OrganizationProfile.objects.get(organization=self.oa).data|changes
    def buyer(self,**changes):
        return {"name":"New buyer","inn":"","kpp":"","address":"","phone":"","email":"","contract":"Demo"}|changes
    def catalog(self,**changes):
        return {"name":"Service","unit":"pc","price":12200,"code":"CODE","kind":"service"}|changes
    def inv(self,**changes):
        return {"party":str(self.pa.id),"number":1,"date":"2026-12-22","due":"2026-12-29","vat":"22","contract":"Demo","lines":[{"name":"Service","unit":"pc","qty":1000,"price":12200}]}|changes
    def test_profile_and_immutable_snapshot(self):
        self.assertEqual(self.post("/profile",{"expected_revision":0,"profile":self.profile(name="Old seller"),"demo":True}).status_code,201)
        self.assertEqual(self.post("/buyers",{"expected_revision":1,"party":str(self.pa.id),"details":self.buyer(name="Old buyer")}).status_code,201)
        r=self.post("/invoices",{"expected_revision":2,**self.inv()})
        self.assertEqual(r.status_code,201);i=r.json()["id"]
        self.assertEqual(self.post("/profile",{"expected_revision":3,"profile":self.profile(name="New seller"),"demo":True}).status_code,201)
        self.assertEqual(self.post("/buyers",{"expected_revision":4,"party":str(self.pa.id),"details":self.buyer(name="New buyer")}).status_code,201)
        detail=self.c.get(self.base+"/invoices/"+i,secure=True).json()
        self.assertEqual((detail["seller"]["name"],detail["buyer"]["name"],detail["payment_qr_available"]),("Old seller","Old buyer",False))
        from django.db import IntegrityError,transaction
        with self.assertRaises(IntegrityError),transaction.atomic():
            InvoiceSnapshot.objects.filter(invoice_id=i).update(seller={"name":"bad"})
    def test_registry_details_separate_preserve_legacy(self):
        from .models import PartyRegistryDetails
        from .records import BUYER_KEYS
        from .test_counterparty_lookup import INN,OGRN
        registry={"ogrn":OGRN,"full_name":"ООО полное название","management_name":"Условный руководитель","management_post":"Директор","entrepreneur_name":""}
        details=self.buyer(name="Old buyer",inn=INN,kpp="123456789",phone="manual")
        data={"expected_revision":0,"party":str(self.pa.id),"details":details,"registry":registry}
        r=self.post("/buyers",data);self.assertEqual(r.status_code,201);self.assertEqual(r.json()["registry"],registry)
        self.assertEqual(set(PartyDetails.objects.get(party=self.pa).data),BUYER_KEYS)
        self.assertEqual(self.post("/invoices",{"expected_revision":1,**self.inv()}).status_code,201)
        self.assertEqual(set(InvoiceSnapshot.objects.get(invoice__party=self.pa).buyer),BUYER_KEYS)
        # A legacy client edits the same entity without registry field: preserve stored values.
        self.assertEqual(self.post("/buyers",{"expected_revision":2,"party":str(self.pa.id),"details":details|{"phone":"manual2"}}).status_code,201)
        row=self.c.get(self.base+"/buyers?selected="+str(self.pa.pk),secure=True).json()["rows"][0]
        self.assertEqual(row["registry"],registry);self.assertEqual(row["details"]["phone"],"manual2")
        # A legacy release may have changed identity in-place: registry_for must hide stale metadata.
        p=PartyDetails.objects.get(party=self.pa);p.data=details|{"kpp":"123456780"};p.save()
        row=self.c.get(self.base+"/buyers?selected="+str(self.pa.pk),secure=True).json()["rows"][0]
        self.assertEqual(row["registry"],{})
        self.assertEqual(self.post("/buyers",{"expected_revision":3,"party":str(self.pa.id),"details":details|{"kpp":"123456780"}}).status_code,201)
        self.assertFalse(PartyRegistryDetails.objects.filter(party=self.pa).exists())
        self.assertEqual(self.post("/buyers",{"expected_revision":4,"party":str(self.pa.id),"details":details,"registry":registry|{"ogrn":"invalid"}}).status_code,400)
    def test_demo_cannot_turn_live_or_use_bank(self):
        self.assertEqual(self.post("/profile",{"expected_revision":0,"profile":self.profile(acc="123"),"demo":True}).status_code,400)
        self.assertEqual(self.post("/profile",{"expected_revision":0,"profile":self.profile(),"demo":False}).status_code,400)
    def test_bank_checksums(self):
        # Create synthetic check digit values, not real bank details.
        digits="123456789"; weights=[2,4,10,3,5,9,4,6,8]
        inn=digits+str(sum(int(a)*b for a,b in zip(digits,weights))%11%10)
        self.assertTrue(valid_inn(inn));self.assertFalse(valid_inn(inn[:-1]+str((int(inn[-1])+1)%10)))
        bic="123456789"
        for corr in (True,False):
            acc=next("1"*19+str(i) for i in range(10) if account_valid(bic,"1"*19+str(i),corr))
            self.assertTrue(account_valid(bic,acc,corr));self.assertFalse(account_valid(bic,acc[:-1]+str((int(acc[-1])+1)%10),corr))
    def test_buyer_and_catalog_isolation(self):
        self.assertEqual(self.post("/buyers",{"expected_revision":0,"party":str(self.pb.id),"details":self.buyer()}).status_code,404)
        self.assertEqual(self.post("/buyers",{"expected_revision":0,"party":str(self.pa.id),"details":self.buyer(inn="1234567890")}).status_code,201)
        self.assertEqual(self.post("/buyers",{"expected_revision":1,"party":None,"details":self.buyer(inn="1234567890")}).status_code,409)
        r=self.post("/catalog",{"expected_revision":1,"item":None,"details":self.catalog()})
        self.assertEqual(r.status_code,201);item=r.json()["id"]
        self.assertEqual(self.post("/catalog",{"expected_revision":2,"item":None,"details":self.catalog()}).status_code,409)
        self.assertEqual(self.post("/catalog",{"expected_revision":2,"item":item,"details":self.catalog(price=200)}).status_code,201)
        self.assertEqual(self.c.get(self.base+"/catalog",secure=True).json()["rows"][0]["price"],200)
    def test_active_catalog_type_filter_keeps_org_and_archive_scope(self):
        for rev,(name,kind) in enumerate([("Lift service","service"),("Lift part","goods"),("Archived service","service")]):
            r=self.post("/catalog",{"expected_revision":rev,"item":None,"details":self.catalog(name=name,kind=kind,code=str(rev))})
            self.assertEqual(r.status_code,201)
        archived=CatalogItem.objects.get(organization=self.oa,name="Archived service")
        self.assertEqual(self.post("/catalog/archive",{"expected_revision":3,"item":str(archived.id),"archived":True}).status_code,201)
        CatalogItem.objects.create(organization=self.ob,name="Lift secret",unit="pc",price=100,kind="service",code="secret")
        for kind,names in [("service",["Lift service"]),("goods",["Lift part"]),("",["Lift part","Lift service"])]:
            data=self.c.get(self.base+"/catalog",{"active":"1","kind":kind,"q":"lift"},secure=True)
            self.assertEqual(data.status_code,200)
            self.assertEqual([x["name"] for x in data.json()["rows"]],names)
            self.assertEqual(data.json()["count"],len(names))
        self.assertEqual(self.c.get(self.base+"/catalog",{"kind":"bad"},secure=True).status_code,400)

    def test_viewer_does_not_mutate_even_replay(self):
        key=uuid4()
        data={"expected_revision":0,"item":None,"details":self.catalog()}
        self.assertEqual(self.post("/catalog",data,key).status_code,201)
        Membership.objects.filter(user=self.a,organization=self.oa).update(role="viewer")
        self.assertEqual(self.post("/catalog",data,key).status_code,403)
        self.assertEqual(self.post("/parties",{"expected_revision":1,"name":"X"}).status_code,403)
        self.assertEqual(self.post("/invoices",{"expected_revision":1,**self.inv()}).status_code,403)
        self.assertEqual(self.c.get(self.base+"/catalog",secure=True).status_code,200)
        Membership.objects.filter(user=self.a,organization=self.oa).update(role="editor")
        self.assertEqual(self.post("/profile",{"expected_revision":1,"profile":self.profile(),"demo":True}).status_code,403)
    def test_draft_edit_issue_once(self):
        r=self.post("/drafts",{"expected_revision":0,"draft":None,"invoice":self.inv()})
        self.assertEqual(r.status_code,201);dr=r.json()["id"]
        self.assertEqual(Invoice.objects.count(),0);self.assertEqual(Movement.objects.count(),0)
        self.assertEqual(self.post("/drafts",{"expected_revision":1,"draft":dr,"invoice":self.inv(number=2)}).status_code,201)
        key=uuid4()
        r=self.post("/drafts/issue",{"expected_revision":2,"draft":dr},key)
        self.assertEqual(r.status_code,201)
        self.assertEqual(self.post("/drafts/issue",{"expected_revision":2,"draft":dr},key).status_code,200)
        self.assertEqual(self.post("/drafts/issue",{"expected_revision":3,"draft":dr}).status_code,409)
        self.assertEqual(Invoice.objects.count(),1);self.assertEqual(Invoice.objects.get().number,2)
        self.assertEqual(self.c.get(self.base+"/drafts",secure=True).json()["count"],0)
        self.assertEqual(self.post("/drafts",{"expected_revision":3,"draft":dr,"invoice":self.inv(number=3)}).status_code,409)
    def test_profile_required_and_scope(self):
        OrganizationProfile.objects.filter(organization=self.oa).delete()
        self.assertEqual(self.post("/invoices",{"expected_revision":0,**self.inv()}).status_code,409)
        self.assertEqual(self.post("/drafts",{"expected_revision":0,"draft":None,"invoice":self.inv(party=str(self.pb.id))}).status_code,404)

    def test_no_profile_draft_and_legacy_draft_not_silently_live(self):
        OrganizationProfile.objects.filter(organization=self.oa).delete()
        denied=self.post("/drafts",{"expected_revision":0,"draft":None,"invoice":self.inv()})
        self.assertEqual((denied.status_code,denied.json()["error"]),(409,"seller_profile_required"))
        self.assertFalse(InvoiceDraft.objects.filter(organization=self.oa).exists())
        # Legacy draft created by old version before configuring a seller.
        InvoiceDraft.objects.create(organization=self.oa,party=self.pa,data=self.inv(number=1))
        digits="123456789"; weights=[2,4,10,3,5,9,4,6,8]
        inn=digits+str(sum(int(a)*b for a,b in zip(digits,weights))%11%10)
        bic="123456789"
        acc=next("1"*19+str(i) for i in range(10) if account_valid(bic,"1"*19+str(i)))
        corr=next("2"*19+str(i) for i in range(10) if account_valid(bic,"2"*19+str(i),True))
        data={"name":"Synthetic","inn":inn,"kpp":"123456789","address":"","bank":"Synthetic bank","bic":bic,"acc":acc,"corr":corr,"vat":"none","days":7,"sign":""}
        r=self.post("/profile",{"expected_revision":0,"profile":data,"demo":False})
        self.assertEqual((r.status_code,r.json()["error"]),(409,"legacy_financial_data_requires_review"))
        self.assertEqual(InvoiceDraft.objects.filter(organization=self.oa).count(),1)

    def test_legacy_invoice_cannot_silently_become_live(self):
        r=self.post("/invoices",{"expected_revision":0,**self.inv()})
        self.assertEqual(r.status_code,201)
        OrganizationProfile.objects.filter(organization=self.oa).delete()
        digits="123456789"; weights=[2,4,10,3,5,9,4,6,8]
        inn=digits+str(sum(int(a)*b for a,b in zip(digits,weights))%11%10)
        bic="123456789"
        acc=next("1"*19+str(i) for i in range(10) if account_valid(bic,"1"*19+str(i)))
        corr=next("2"*19+str(i) for i in range(10) if account_valid(bic,"2"*19+str(i),True))
        data={"name":"Synthetic","inn":inn,"kpp":"123456789","address":"","bank":"Synthetic bank","bic":bic,"acc":acc,"corr":corr,"vat":"none","days":7,"sign":""}
        self.assertEqual(self.post("/profile",{"expected_revision":1,"profile":data,"demo":False}).status_code,409)
        self.assertFalse(OrganizationProfile.objects.filter(organization=self.oa).exists())

    def test_archive_keeps_old_debt_but_blocks_new_invoice(self):
        i=self.post("/invoices",{"expected_revision":0,**self.inv()}).json()["id"]
        self.assertEqual(self.post("/buyers/archive",{"expected_revision":1,"party":str(self.pa.id),"archived":True}).status_code,201)
        self.assertEqual(self.post("/invoices",{"expected_revision":2,**self.inv(number=2)}).status_code,404)
        move={"expected_revision":2,"party":str(self.pa.id),"invoice":i,"kind":"pay","date":"2026-12-22","value":100,"contract":"Demo","reference":"test"}
        self.assertEqual(self.post("/movements",move).status_code,201)
        self.assertEqual(self.c.get(self.base+"/invoices/"+i,secure=True).json()["paid"],100)
    def test_legacy_payment_rejected(self):
        i=self.post("/invoices",{"expected_revision":0,**self.inv()}).json()["id"]
        InvoiceSnapshot.objects.filter(invoice_id=i).delete()
        move={"expected_revision":1,"party":str(self.pa.id),"invoice":i,"kind":"pay","date":"2026-12-22","value":100,"contract":"Demo","reference":"test"}
        self.assertEqual(self.post("/movements",move).status_code,409)
        self.assertFalse(Movement.objects.exists())

    def test_owner_cli_explicit_and_last_owner_guard(self):
        from django.core.management import call_command,CommandError
        from io import StringIO
        out=StringIO()
        call_command("mini_create_organization",name="New synthetic",owner=self.a.username,stdout=out)
        new=out.getvalue().strip()
        self.assertEqual(Membership.objects.get(organization_id=new,user=self.a).role,"owner")
        with self.assertRaises(CommandError):call_command("mini_membership",organization=new,username=self.a.username,role="revoke",stdout=StringIO())
        call_command("mini_membership",organization=new,username=self.b.username,role="editor",stdout=StringIO())
        self.assertEqual(Membership.objects.get(organization_id=new,user=self.b).role,"editor")
        self.assertFalse(Membership.objects.filter(organization=self.oa,user=self.b).exists())
        call_command("mini_membership",organization=new,username=self.b.username,role="revoke",stdout=StringIO())
        self.assertFalse(Membership.objects.filter(organization_id=new,user=self.b).exists())

    def test_posted_invoice_and_lines_cannot_be_rewritten(self):
        from django.db import IntegrityError,transaction
        from .models import InvoiceLine
        i=self.post("/invoices",{"expected_revision":0,**self.inv()}).json()["id"]
        with self.assertRaises(IntegrityError),transaction.atomic():
            Invoice.objects.filter(id=i).update(total=1)
        with self.assertRaises(IntegrityError),transaction.atomic():
            InvoiceLine.objects.filter(invoice_id=i).update(total=1)
        with self.assertRaises(IntegrityError),transaction.atomic():
            InvoiceLine.objects.create(invoice_id=i,position=2,name="bad",unit="pc",qty=1,price=0,total=0)
        self.assertEqual(self.post("/invoices/void",{"expected_revision":1,"invoice":i}).status_code,201)
        with self.assertRaises(IntegrityError),transaction.atomic():
            Invoice.objects.filter(id=i).update(status="issued")

    def test_draft_reserves_number_and_note_edit(self):
        data={"expected_revision":0,"draft":None,"invoice":self.inv(note="first\nline")}
        dr=self.post("/drafts",data).json()["id"]
        self.assertEqual(self.post("/invoices",{"expected_revision":1,**self.inv()}).status_code,409)
        self.assertEqual(self.post("/drafts",{"expected_revision":1,"draft":None,"invoice":self.inv()}).status_code,409)
        self.assertEqual(self.post("/drafts",{"expected_revision":1,"draft":dr,"invoice":self.inv(note="")}).status_code,201)
        self.assertEqual(self.post("/drafts",{"expected_revision":2,"draft":dr,"invoice":self.inv(note="final\nline")}).status_code,201)
        r=self.post("/drafts/issue",{"expected_revision":3,"draft":dr})
        self.assertEqual(r.status_code,201)
        self.assertEqual(self.c.get(self.base+"/invoices/"+r.json()["id"],secure=True).json()["note"],"final\nline")
