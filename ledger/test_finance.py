from uuid import uuid4
from django.test import TestCase,Client
from .models import Party,Invoice,InvoiceLine,Movement,Operation
from .tests import setup_org

class Finance(TestCase):
    def setUp(self):
        self.a,self.b,self.oa,self.ob=setup_org()
        self.pa=Party.objects.create(organization=self.oa,name="A")
        self.pb=Party.objects.create(organization=self.ob,name="B")
        self.c=Client(enforce_csrf_checks=True)
        self.c.force_login(self.a)
        self.c.get("/api/v1/session",secure=True)
        self.csrf=self.c.cookies["csrftoken"].value
        self.base=f"/api/v1/orgs/{self.oa.id}"
    def post(self,path,data,key=None):
        return self.c.post(self.base+path,data,content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=self.csrf,HTTP_IDEMPOTENCY_KEY=str(key or uuid4()))
    def inv(self,**changes):
        return dict(expected_revision=0,party=str(self.pa.id),number=1,date="2026-12-22",due="2026-12-29",vat="22",contract="Demo",lines=[{"name":"Service","unit":"pc","qty":1000,"price":12200}])|changes
    def move(self,i,**changes):
        return dict(expected_revision=1,party=str(self.pa.id),invoice=i,kind="pay",date="2026-12-22",value=5000,contract="Demo",reference="demo")|changes
    def test_issue_does_not_create_sale(self):
        r=self.post("/invoices",self.inv())
        self.assertEqual(r.status_code,201)
        self.assertEqual(r.json()["total"],12200)
        self.assertEqual(r.json()["vat_total"],2200)
        self.assertEqual(Movement.objects.count(),0)
        self.assertEqual(InvoiceLine.objects.get().total,12200)
        result=self.c.get(self.base+"/invoices",secure=True).json()
        self.assertEqual(result["rows"][0]["due"],12200)
    def test_rounding(self):
        r=self.post("/invoices",self.inv(lines=[{"name":"x","unit":"m","qty":500,"price":3}]))
        self.assertEqual(r.status_code,201);self.assertEqual(r.json()["total"],2)
    def test_partial_and_limit(self):
        i=self.post("/invoices",self.inv()).json()["id"]
        key=uuid4()
        r=self.post("/movements",self.move(i),key)
        self.assertEqual(r.status_code,201)
        self.assertEqual(self.post("/movements",self.move(i),key).status_code,200)
        self.assertEqual(self.post("/movements",self.move(i,expected_revision=2,value=7201)).status_code,409)
        self.assertEqual(self.post("/movements",self.move(i,expected_revision=2,value=7200)).status_code,201)
        rows=self.c.get(self.base+"/invoices",secure=True).json()["rows"]
        self.assertEqual(rows[0]["due"],0);self.assertEqual(rows[0]["paid"],12200)
        self.assertEqual(Movement.objects.count(),2)
    def test_annual_unique(self):
        self.assertEqual(self.post("/invoices",self.inv()).status_code,201)
        self.assertEqual(self.post("/invoices",self.inv(expected_revision=1)).status_code,409)
        self.assertEqual(self.post("/invoices",self.inv(expected_revision=1,date="2027-01-01",due="2027-01-02")).status_code,201)
    def test_validation(self):
        for d in [self.inv(due="2026-12-01"),self.inv(vat="17"),self.inv(party=str(self.pb.id)),self.inv(lines=[{"name":"x","unit":"m","qty":True,"price":1}]),self.inv(lines=[]),self.inv(lines=[{"name":"x","unit":"m","qty":999999999,"price":999999999999}])]:
            self.assertIn(self.post("/invoices",d).status_code,[400,404])
        self.assertFalse(Invoice.objects.exists());self.assertFalse(Operation.objects.exists())
    def test_link_check_and_void(self):
        i=self.post("/invoices",self.inv()).json()["id"]
        self.assertEqual(self.post("/movements",self.move(i,party=str(self.pb.id))).status_code,404)
        self.assertEqual(self.post("/movements",self.move(i,contract="Wrong")).status_code,400)
        self.assertEqual(self.post("/movements",self.move(i,kind="refund")).status_code,400)
        self.assertEqual(self.post("/invoices/void",{"expected_revision":1,"invoice":i}).status_code,201)
        self.assertEqual(self.post("/movements",self.move(i,expected_revision=2)).status_code,400)
    def test_statement_balance_and_cancellation(self):
        i=self.post("/invoices",self.inv()).json()["id"]
        for n,d in enumerate([
          self.move(None,kind="debit",date="2026-12-01",value=1000),
          self.move(i,kind="sale",value=12200),
          self.move(i,kind="pay",value=5000),
          self.move(None,kind="refund",value=500),
          self.move(None,kind="back",value=100)
        ],1):
            d["expected_revision"]=n
            self.assertEqual(self.post("/movements",d).status_code,201)
        self.assertEqual(self.post("/invoices/void",{"expected_revision":6,"invoice":i}).status_code,409)
        r=self.c.get(f"{self.base}/parties/{self.pa.id}/statement?from=2026-12-22&to=2026-12-22&contract=Demo",secure=True)
        self.assertEqual(r.status_code,200)
        d=r.json()
        self.assertEqual([d[k] for k in ["start","debit","credit","end"]],[1000,12700,5100,8600])
        self.assertEqual(self.c.get(f"{self.base}/parties/{self.pb.id}/statement?from=2026-12-22&to=2026-12-22",secure=True).status_code,404)
    def test_other_org(self):
        i=self.post("/invoices",self.inv()).json()["id"]
        self.c.force_login(self.b)
        self.c.get("/api/v1/session",secure=True)
        self.csrf=self.c.cookies["csrftoken"].value
        self.assertEqual(self.c.get(self.base+"/invoices",secure=True).status_code,404)
        self.assertEqual(self.post("/invoices/void",{"expected_revision":1,"invoice":i}).status_code,404)

    def test_db_rejects_cross_org_links(self):
        from django.db import IntegrityError,transaction
        from datetime import date
        kwargs=dict(organization=self.oa,party=self.pb,buyer_name="B",number=2,year=2026,date=date(2026,12,22),due=date(2026,12,29),vat="22",total=12200,vat_total=2200)
        with self.assertRaises(IntegrityError),transaction.atomic():Invoice.objects.create(**kwargs)
        i=self.post("/invoices",self.inv()).json()["id"]
        with self.assertRaises(IntegrityError),transaction.atomic():
            Movement.objects.create(party=self.pb,invoice_id=i,kind="sale",date=date(2026,12,22),value=12200,contract="Demo")
        self.pb.organization=self.oa
        with self.assertRaises(IntegrityError),transaction.atomic():self.pb.save()

    def test_duplicate_reference_and_future_movement(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import Organization
        i=self.post("/invoices",self.inv()).json()["id"]
        for changes in ({"reference":""},{"reference":" "},{"date":(timezone.localdate()+timedelta(days=1)).isoformat()}):
            self.assertEqual(self.post("/movements",self.move(i,**changes)).status_code,400)
        key=uuid4()
        self.assertEqual(self.post("/movements",self.move(i),key).status_code,201)
        self.assertEqual(self.post("/movements",self.move(i),key).status_code,200)
        self.assertEqual(self.post("/movements",self.move(i,expected_revision=2,reference=" demo ")).status_code,409)
        self.assertEqual(Organization.objects.get(id=self.oa.id).revision,2)
        self.assertEqual(Movement.objects.count(),1)

    def test_bounded_statement_keeps_exact_total(self):
        from datetime import date
        Movement.objects.bulk_create([Movement(party=self.pa,kind="sale",date=date(2026,12,22),value=100,reference=str(i)) for i in range(101)])
        base=f"{self.base}/parties/{self.pa.id}/statement?from=2026-12-22&to=2026-12-22"
        a=self.c.get(base,secure=True).json()
        b=self.c.get(base+"&page=2",secure=True).json()
        self.assertEqual((len(a["rows"]),len(b["rows"]),a["count"],a["end"],b["end"]),(100,1,101,10100,10100))
        self.assertEqual(a["revision"],b["revision"])
        self.assertEqual(len(set(x["id"] for x in a["rows"]).intersection(x["id"] for x in b["rows"])),0)

    def test_aggregate_limit(self):
        from unittest.mock import patch
        with patch("ledger.finance.MAX_AGGREGATE",15000):
            self.assertEqual(self.post("/invoices",self.inv()).status_code,201)
            self.assertEqual(self.post("/invoices",self.inv(expected_revision=1,number=2)).status_code,409)
            self.assertEqual(self.post("/movements",self.move(None,kind="debit",value=15000)).status_code,201)
            self.assertEqual(self.post("/movements",self.move(None,kind="debit",value=1,expected_revision=2)).status_code,409)
