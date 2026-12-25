from django.test import TestCase,Client
from django.utils import timezone
from uuid import uuid4
from .tests import setup_org
from .models import Party,StatementDocument,Movement,InvoiceDraft,OrganizationProfile,Membership,Operation,InvoicePrintMeta
from .pdf import amount_words
class StatementDocuments(TestCase):
 def setUp(self):
    self.a,self.b,self.oa,self.ob=setup_org();self.pa=Party.objects.create(organization=self.oa,name="A buyer");self.pb=Party.objects.create(organization=self.ob,name="B buyer")
    self.c=Client(enforce_csrf_checks=True);self.c.force_login(self.a);self.c.get("/api/v1/session",secure=True);self.csrf=self.c.cookies["csrftoken"].value
    self.base=f"/api/v1/orgs/{self.oa.id}"
    self.date=timezone.localdate().isoformat()
 def post(self,path,d,rev,key=None):
    return self.c.post(self.base+path,dict(d,expected_revision=rev),content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=self.csrf,HTTP_IDEMPOTENCY_KEY=str(key or uuid4()))
 def act(self,**changes):
    return {"document":None,"party":str(self.pa.id),"number":None,"date":self.date,"from":self.date,"to":self.date,"contract":""}|changes
 def inv(self,number=None):
    return {"party":str(self.pa.id),"number":number,"date":self.date,"due":self.date,"vat":"none","contract":"","lines":[{"name":"test","unit":"pc","qty":1000,"price":10000}]}
 def test_saved_act_replace_and_no_old_versions(self):
    Movement.objects.create(party=self.pa,kind="sale",date=self.date,value=20000,reference="a")
    key=uuid4()
    r=self.post("/statement-documents",self.act(),0,key);self.assertEqual(r.status_code,201);doc=r.json()["id"]
    self.assertEqual(self.post("/statement-documents",self.act(),0,key).json(),r.json())
    self.assertEqual(StatementDocument.objects.count(),1)
    data=self.c.get(self.base+"/statement-documents/"+doc,secure=True).json()["data"];self.assertEqual(data["end"],20000)
    self.pa.name="Changed";self.pa.save()
    Movement.objects.create(party=self.pa,kind="pay",date=self.date,value=7000,reference="b")
    detail=self.c.get(self.base+"/statement-documents/"+doc,secure=True).json()["data"];self.assertEqual((detail["end"],detail["buyer"]),(20000,"A buyer"))
    pdf=self.c.get(self.base+"/statement-documents/"+doc+"/pdf",{"revision":1},secure=True);self.assertEqual(pdf.status_code,200);self.assertTrue(pdf.content.startswith(b"%PDF-"))
    r=self.post("/statement-documents",self.act(document=doc,number=1),1);self.assertEqual(r.status_code,201);self.assertEqual(r.json()["id"],doc)
    self.assertEqual(StatementDocument.objects.count(),1)
    data=StatementDocument.objects.get(id=doc).data;self.assertEqual((data["end"],data["buyer"]),(13000,"Changed"))
    for op in Operation.objects.all():self.assertNotIn("data",op.result)
 def test_number_scope_manual_and_year(self):
    self.assertEqual(self.post("/statement-documents",self.act(number=9),0).status_code,201)
    self.assertEqual(self.post("/statement-documents",self.act(),1).json()["number"],10)
    self.assertEqual(self.post("/statement-documents",self.act(number=9),2).status_code,409)
    self.assertEqual(self.post("/statement-documents",self.act(number=9,date="2025-01-02"),2).status_code,201)
    self.assertEqual(self.post("/statement-documents",self.act(party=str(self.pb.id)),3).status_code,404)
    Membership.objects.filter(user=self.a,organization=self.oa).update(role="viewer")
    self.assertEqual(self.post("/statement-documents",self.act(),3).status_code,403)
    self.assertEqual(self.c.get(self.base+"/statement-documents",secure=True).json()["count"],3)
 def test_yakutsk_new_year_and_backdated_numbers_independent_orgs(self):
    from datetime import datetime,timezone as utc
    from .models import Invoice
    from zoneinfo import ZoneInfo
    before=datetime(2026,12,31,14,59,tzinfo=utc.utc)
    after=datetime(2026,12,31,15,0,tzinfo=utc.utc)
    with timezone.override(ZoneInfo("Asia/Yakutsk")):
        dec=timezone.localdate(before).isoformat();jan=timezone.localdate(after).isoformat()
    self.assertEqual((dec,jan),("2026-12-31","2027-01-01"))
    def issue(day,rev,party):
        data=self.inv()|{"party":str(party.id),"date":day,"due":day}
        r=self.post("/invoices",data,rev);self.assertEqual(r.status_code,201,r.content)
        return Invoice.objects.get(id=r.json()["id"]).number
    def statement(day,rev,party):
        r=self.post("/statement-documents",self.act(party=str(party.id),date=day,**{"from":day,"to":day}),rev)
        self.assertEqual(r.status_code,201,r.content);return r.json()["number"]
    self.assertEqual([issue(dec,0,self.pa),statement(dec,1,self.pa),issue(jan,2,self.pa),statement(jan,3,self.pa),issue(dec,4,self.pa),statement(dec,5,self.pa)],[1,1,1,1,2,2])
    self.c.force_login(self.b);self.c.get("/api/v1/session",secure=True);self.csrf=self.c.cookies["csrftoken"].value;self.base=f"/api/v1/orgs/{self.ob.id}"
    self.assertEqual([issue(jan,0,self.pb),statement(jan,1,self.pb),issue(dec,2,self.pb),statement(dec,3,self.pb)],[1,1,1,1])
 def test_auto_invoice_number_reserves_draft(self):
    d=self.post("/drafts",{"draft":None,"invoice":self.inv()},0);self.assertEqual(d.status_code,201)
    self.assertEqual(InvoiceDraft.objects.get().data["number"],1)
    self.assertEqual(self.post("/invoices",self.inv(1),1).status_code,409)
    i=self.post("/invoices",self.inv(),1);self.assertEqual(i.status_code,201)
    self.assertEqual(InvoicePrintMeta.objects.get(invoice_id=i.json()["id"]).template,"invoice-v3")
    self.assertEqual(self.c.get(self.base+"/invoices/"+i.json()["id"],secure=True).json()["number"],2)
    self.assertEqual(self.post("/drafts/issue",{"draft":d.json()["id"]},2).status_code,201)
 def test_amount_words(self):
    for n,s in [(2100000,"Двадцать одна тысяча рублей 00 копеек"),(102,"Один рубль 02 копейки"),(1111,"Одиннадцать рублей 11 копеек"),(200001,"Две тысячи рублей 01 копейка"),(100000000000,"Один миллиард рублей 00 копеек")]:self.assertEqual(amount_words(n),s)
 def test_no_reuse_after_renumbering(self):
    a=self.post("/statement-documents",self.act(number=9),0).json()
    self.assertEqual(self.post("/statement-documents",self.act(document=a["id"],number=1),1).status_code,201)
    self.assertEqual(self.post("/statement-documents",self.act(),2).json()["number"],10)
    d=self.post("/drafts",{"draft":None,"invoice":self.inv(19)},3).json()
    self.assertEqual(self.post("/drafts",{"draft":d["id"],"invoice":self.inv(3)},4).status_code,201)
    r=self.post("/drafts",{"draft":None,"invoice":self.inv()},5);self.assertEqual(r.status_code,201)
    self.assertEqual(InvoiceDraft.objects.get(id=r.json()["id"]).data["number"],20)
