from django.test import TestCase,Client
from django.contrib.auth import get_user_model
from django.utils import timezone
from uuid import uuid4
from .tests import setup_org
from .models import Party,Membership,InvoiceSnapshot,Movement,OrganizationProfile
from .pdf import invoice_document,statement_document,money,qty
from .finance import Reject
class PDFTest(TestCase):
 def setUp(self):
    self.a,self.b,self.oa,self.ob=setup_org()
    self.party=Party.objects.create(organization=self.oa,name="Покупатель < тест &")
    self.c=Client(enforce_csrf_checks=True);self.c.force_login(self.a)
    self.c.get("/api/v1/session",secure=True);self.csrf=self.c.cookies["csrftoken"].value
    self.base=f"/api/v1/orgs/{self.oa.id}"
 def post(self,path,data,rev):
    return self.c.post(self.base+path,dict(data,expected_revision=rev),content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=self.csrf,HTTP_IDEMPOTENCY_KEY=str(uuid4()))
 def create(self):
    today=timezone.localdate().isoformat()
    d={"party":str(self.party.id),"number":1,"date":today,"due":today,"vat":"22","contract":"Договор № 1","lines":[{"name":"Работы <тест> & проверка","unit":"шт","qty":1500,"price":10001}],"note":"Комментарий"}
    r=self.post("/invoices",d,0);self.assertEqual(r.status_code,201);return r.json()["id"]
 def test_invoice_immutable_and_permissions(self):
    id=self.create();path=self.base+"/invoices/"+id+"/pdf"
    self.assertEqual(Client().get(path,{"revision":1},secure=True).status_code,401)
    other=Client();other.force_login(self.b)
    self.assertEqual(other.get(path,{"revision":1},secure=True).status_code,404)
    self.assertEqual(self.c.get(path,{"revision":0},secure=True).status_code,409)
    self.assertEqual(self.c.get(path,secure=True).status_code,400)
    r=self.c.get(path,{"revision":1},secure=True);self.assertEqual(r.status_code,200);self.assertTrue(r.content.startswith(b"%PDF-"));self.assertEqual(r["Cache-Control"],"private, no-store")
    self.assertEqual(r["Content-Type"],"application/pdf")
    self.assertEqual(int(r["Content-Length"]),len(r.content))
    self.assertIn("attachment;",r["Content-Disposition"])
    old=r.content
    # Export uses snapshot, not edited organization or buyer.
    self.party.name="Новый покупатель";self.party.save()
    pr=OrganizationProfile.objects.get(organization=self.oa);pr.data["name"]="Новый поставщик";pr.save()
    # ReportLab document IDs/timestamps may differ; verify snapshot source directly, bytes aren't a stable hash.
    self.assertEqual(InvoiceSnapshot.objects.get(invoice_id=id).buyer["name"],"Покупатель < тест &")
    self.assertEqual(self.c.get(path,{"revision":1},secure=True).status_code,200)
    Membership.objects.filter(user=self.a,organization=self.oa).update(role="viewer")
    self.assertEqual(self.c.get(path,{"revision":1},secure=True).status_code,200)
    Membership.objects.filter(user=self.a,organization=self.oa).delete()
    self.assertEqual(self.c.get(path,{"revision":1},secure=True).status_code,404)
 def test_statement_limit_and_exact_calculation(self):
    id=self.create();today=timezone.localdate().isoformat()
    self.assertEqual(self.post("/movements",{"party":str(self.party.id),"invoice":id,"kind":"pay","date":today,"value":3000,"contract":"Договор № 1","reference":"Платёж 1"},1).status_code,201)
    path=self.base+"/parties/"+str(self.party.id)+"/statement"
    params={"from":today,"to":today,"revision":2}
    d=self.c.get(path,params,secure=True).json();self.assertEqual((d["debit"],d["credit"],d["end"]),(0,3000,-3000))
    r=self.c.get(path+"/pdf",params,secure=True);self.assertEqual(r.status_code,200);self.assertTrue(r.content.startswith(b"%PDF-"))
    Movement.objects.bulk_create([Movement(party=self.party,kind="sale",date=today,value=1,contract="",reference="r"+str(i)) for i in range(1000)])
    self.assertEqual(self.c.get(path+"/pdf",params,secure=True).json()["error"],"statement_export_limit")
 def test_void_document_and_unicode(self):
    id=self.create();path=self.base+"/invoices/"+id+"/pdf"
    self.assertEqual(self.post("/invoices/void",{"invoice":id},1).status_code,201)
    self.assertEqual(self.c.get(path,{"revision":2},secure=True).status_code,200)
    self.assertEqual(money(-3000),"−30,00");self.assertEqual(qty(1500),"1,5")
    from .pdf import para
    with self.assertRaises(Reject):para("Unsupported 🧮")
