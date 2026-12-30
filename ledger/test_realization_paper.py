from django.db import IntegrityError,transaction
from django.test import TestCase,Client
from django.utils import timezone
from uuid import uuid4
import subprocess,hashlib
from unittest.mock import patch
from .models import Party,PartyDetails,OrganizationProfile,Membership,Movement,Operation,Organization,RealizationDocument
from .tests import setup_org

class Paper(TestCase):
    def setUp(self):
        self.a,self.b,self.oa,self.ob=setup_org()
        self.pa=Party.objects.create(organization=self.oa,name="Покупатель")
        prof=OrganizationProfile.objects.get(organization=self.oa);prof.data["address"]="Адрес поставщика";prof.save()
        PartyDetails.objects.create(party=self.pa,data=dict(name="Покупатель",inn="",kpp="",address="Адрес покупателя",phone="",email="",contract=""))
        self.c=Client(enforce_csrf_checks=True);self.c.force_login(self.a);self.c.get("/api/v1/session",secure=True)
        self.base=f"/api/v1/orgs/{self.oa.id}/realizations"
    def rev(self):return Organization.objects.get(pk=self.oa.pk).revision
    def post(self,path,payload,key=None,rev=None):
        return self.c.post(self.base+path,dict(expected_revision=self.rev() if rev is None else rev,**payload),content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=self.c.cookies["csrftoken"].value,HTTP_IDEMPOTENCY_KEY=str(key or uuid4()))
    def prepare(self,kind="act",**extra):
        today=timezone.localdate().isoformat()
        d=dict(party=str(self.pa.pk),invoice=None,kind=kind,date=today,event_date=today,number=None,contract="Договор 1",vat="none",lines=[dict(name="Монтаж",unit="усл",qty=230,price=395000,kind="service" if kind=="act" else "goods")],seller_position="Директор",seller_name="Иванов И.И.",buyer_position="Директор",buyer_name="Петров П.П.")
        if kind=="upd2":d["transfer"]=dict(consignor="Поставщик",consignor_address="Адрес поставщика",consignee="Покупатель",consignee_address="Адрес покупателя",transport="",other_transfer="",received_date=None,other_receipt="",seller_responsible_position="Директор",seller_responsible_name="Иванов И.И.",buyer_responsible_position="Директор",buyer_responsible_name="Петров П.П.")
        d.update(extra)
        q=self.post("",dict(draft=None,document=d));self.assertEqual(q.status_code,201,q.content)
        i=q.json()["id"];q=self.post("/prepare",dict(draft=i));self.assertEqual(q.status_code,201,q.content);return i
    def get(self,i,path):return self.c.get(self.base+"/"+i+path,{"revision":self.rev()},secure=True)
    def test_paper_both_immutable_idempotent_and_pdf(self):
        from .models import RealizationPaper
        for kind in ("act","upd2"):
            i=self.prepare(kind);d=RealizationDocument.objects.get(pk=i).data
            self.assertEqual(self.get(i,"/paper").status_code,404)
            key=uuid4();rev=self.rev()
            r=self.post("/paper",{"document":i},key,rev);self.assertEqual(r.status_code,201,r.content)
            self.assertEqual(self.post("/paper",{"document":i},key,rev).status_code,200)
            self.assertEqual(self.post("/paper",{"document":i}).status_code,409)
            assert RealizationDocument.objects.get(pk=i).data==d
            p=self.get(i,"/paper");self.assertEqual(p.status_code,200,p.content[:100])
            self.assertEqual(p.content,self.get(i,"/paper").content)
            pr=OrganizationProfile.objects.get(organization=self.oa)
            pr.data["address"]="Обновлённый адрес";pr.save()
            pd=PartyDetails.objects.get(party=self.pa);pd.data["address"]="Новый адрес";pd.save()
            self.assertEqual(p.content,self.get(i,"/paper").content)
            self.assertEqual(hashlib.sha256(p.content).hexdigest(),RealizationPaper.objects.get(document_id=i).digest)
            printed=subprocess.check_output(["pdftotext","-layout","-","-"],input=p.content).decode()
            self.assertIn("908,50",printed);self.assertIn("ДЕМО",printed);self.assertIn("Подпись:",printed)
            with self.assertRaises(IntegrityError),transaction.atomic():RealizationPaper.objects.filter(document_id=i).update(digest="0"*64)
            with self.assertRaises(IntegrityError),transaction.atomic():RealizationPaper.objects.filter(document_id=i).delete()
        self.assertEqual(Movement.objects.count(),0)
    def test_cross_scope_csrf_viewer_and_stale(self):
        i=self.prepare()
        self.assertEqual(self.c.post(self.base+"/paper",{"document":i},secure=True).status_code,403)
        self.assertEqual(self.post("/paper",{"document":i},rev=self.rev()-1).status_code,409)
        self.c.force_login(self.b);self.c.get("/api/v1/session",secure=True)
        self.assertEqual(self.post("/paper",{"document":i}).status_code,404)
        Membership.objects.create(organization=self.oa,user=self.b,role="viewer")
        self.assertEqual(self.post("/paper",{"document":i}).status_code,403)
        self.c.force_login(self.a);self.c.get("/api/v1/session",secure=True)
        self.assertEqual(self.post("/paper",{"document":i}).status_code,201)
        self.c.force_login(self.b);self.c.get("/api/v1/session",secure=True)
        self.assertEqual(self.get(i,"/paper").status_code,403)
    def test_live_synthetic_identifiers_and_year_guard(self):
        from .test_stamp_assets import acct,number
        pr=OrganizationProfile.objects.get(organization=self.oa);bic="123456789"
        pr.demo=False;pr.data.update(inn=number("123456789",[2,4,10,3,5,9,4,6,8]),kpp="123456789",bank="Синтетический банк",bic=bic,acc=acct(bic,"1234567890123456789"),corr=acct(bic,"1234567890123456789",True));pr.save()
        pd=PartyDetails.objects.get(party=self.pa);pd.data["inn"]=number("987654321",[2,4,10,3,5,9,4,6,8]);pd.save()
        i=self.prepare();r=self.post("/paper",{"document":i});self.assertEqual(r.status_code,201,r.content)
        p=self.get(i,"/paper");self.assertEqual(p.status_code,200,p.content[:100])
        printed=subprocess.check_output(["pdftotext","-layout","-","-"],input=p.content).decode()
        self.assertIn("НЕ ПОДПИСАН",printed);self.assertNotIn("ДЕМО",printed);self.assertIn(pr.data["acc"],printed)
        from . import realization_paper as renderer
        with patch.object(renderer,"new_paper_template",return_value="realization-paper-v1"):
            old=self.prepare();self.assertEqual(self.post("/paper",{"document":old}).status_code,201)
        self.assertNotIn(pr.data["acc"],subprocess.check_output(["pdftotext","-layout","-","-"],input=self.get(old,"/paper").content).decode())
        # A previous-year number must not be used for a new unsigned print reservation.
        i=self.prepare(date="2025-12-20",event_date="2025-12-19")
        self.assertEqual(self.post("/paper",{"document":i}).json()["error"],"paper_number_year_review_required")

    def test_act_without_contract_remains_printable(self):
        i=self.prepare(contract="")
        r=self.post("/paper",{"document":i});self.assertEqual(r.status_code,201,r.content)
        p=self.get(i,"/paper");self.assertEqual(p.status_code,200,p.content[:100])
        text=subprocess.check_output(["pdftotext","-layout","-","-"],input=p.content).decode()
        self.assertIn("Основание: —",text)

    def test_demo_unknown_addresses_not_invented(self):
        pr=OrganizationProfile.objects.get(organization=self.oa);pr.data["address"]="";pr.save()
        pd=PartyDetails.objects.get(party=self.pa);pd.data["address"]="";pd.save()
        i=self.prepare();r=self.post("/paper",{"document":i});self.assertEqual(r.status_code,201,r.content)
        p=self.get(i,"/paper");self.assertEqual(p.status_code,200,p.content[:100])
        text=subprocess.check_output(["pdftotext","-layout","-","-"],input=p.content).decode()
        self.assertIn("ДЕМО",text);self.assertNotIn("Адрес поставщика",text);self.assertNotIn("Адрес покупателя",text)

    def test_paper_direct_draft_unknown_recipient(self):
        today=timezone.localdate().isoformat()
        transfer=dict(consignor="Поставщик",consignor_address="Адрес поставщика",consignee="Покупатель",consignee_address="Адрес покупателя",transport="",other_transfer="",received_date=None,other_receipt="",seller_responsible_position="Директор",seller_responsible_name="Иванов И.И.",buyer_responsible_position="",buyer_responsible_name="")
        d=dict(party=str(self.pa.pk),invoice=None,kind="upd2",date=today,event_date=today,number=None,contract="Договор 1",vat="none",lines=[dict(name="Канат",unit="кг",qty=230,price=395000,kind="goods")],seller_position="Директор",seller_name="Иванов И.И.",buyer_position="",buyer_name="",transfer=transfer)
        q=self.post("",dict(draft=None,document=d));self.assertEqual(q.status_code,201,q.content)
        i=q.json()["id"];rev=self.rev()
        q=self.post("/prepare",dict(draft=i));self.assertEqual(q.status_code,400,q.content);self.assertEqual(self.rev(),rev)
        q=self.post("/paper",dict(document=i));self.assertEqual(q.status_code,201,q.content)
        r=RealizationDocument.objects.get(pk=i);self.assertEqual(r.status,"prepared");self.assertEqual(r.number,1);self.assertEqual(r.data["buyer_name"],"");self.assertEqual(r.data["transfer"]["buyer_responsible_name"],"")
        p=self.get(i,"/paper");self.assertEqual(p.status_code,200,p.content[:100])
        txt=subprocess.check_output(["pdftotext","-layout","-","-"],input=p.content).decode();self.assertIn("ФИО: ___________________",txt);self.assertIn("Должность: ___________________",txt)
        self.assertEqual(Movement.objects.count(),0)
