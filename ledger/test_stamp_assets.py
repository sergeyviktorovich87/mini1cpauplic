import base64
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4
from PIL import Image
from django.test import TestCase,Client
from django.db import IntegrityError,transaction
from django.utils import timezone
from .models import OrganizationProfile,PartyDetails,Party,Membership,PrintAsset,InvoicePrintAssets
from .tests import setup_org

def png(color="red",size=(96,48),fmt="PNG"):
    image=Image.new("RGB",size,color)
    out=BytesIO();image.save(out,format=fmt)
    return base64.b64encode(out.getvalue()).decode()

def number(prefix,weights):
    return prefix+str(sum(int(c)*w for c,w in zip(prefix,weights))%11%10)
def acct(bic,prefix,corr=False):
    for i in range(10):
        n=prefix+str(i)
        from .records import account_valid
        if account_valid(bic,n,corr):return n
    raise AssertionError()

class StampAssetsTest(TestCase):
    def setUp(self):
        self.a,self.b,self.oa,self.ob=setup_org()
        for o in (self.oa,self.ob):
            pr=OrganizationProfile.objects.get(organization=o)
            bic="123456789"
            pr.demo=False;pr.data.update(inn=number("123456789",[2,4,10,3,5,9,4,6,8]),kpp="123456789",bank="Синтетический банк",bic=bic,acc=acct(bic,"1234567890123456789"),corr=acct(bic,"1234567890123456789",True))
            pr.save()
        self.party=Party.objects.create(organization=self.oa,name="Покупатель")
        PartyDetails.objects.create(party=self.party,data={k:"" for k in ("name","inn","kpp","address","phone","email","contract")})
        self.c=Client(enforce_csrf_checks=True)
        self.login(self.a)
        self.base=f"/api/v1/orgs/{self.oa.id}"
    def login(self,u):
        self.c.force_login(u);self.c.get("/api/v1/session",secure=True);self.csrf=self.c.cookies["csrftoken"].value
    def post(self,path,data,rev=None,base=None,key=None):
        self.oa.refresh_from_db()
        return self.c.post((base or self.base)+path,dict(data,expected_revision=self.oa.revision if rev is None else rev),content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=self.csrf,HTTP_IDEMPOTENCY_KEY=str(key or uuid4()))
    def upload(self,kind="stamp",image=None,mime="image/png"):
        return self.post("/print-assets",dict(kind=kind,mime=mime,image=png() if image is None else image))
    def invoice(self,number=1,**kwargs):
        today=timezone.localdate().isoformat()
        return dict(party=str(self.party.id),number=number,date=today,due=today,vat="none",contract="",lines=[dict(name="Товар",unit="кг",qty=230,price=395000)])|kwargs
    def pdf(self,i):
        self.oa.refresh_from_db()
        with patch("reportlab.rl_config.invariant",1):
            r=self.c.get(self.base+"/invoices/"+i+"/pdf",{"revision":self.oa.revision},secure=True)
        self.assertEqual(r.status_code,200);self.assertEqual(r["Cache-Control"],"private, no-store")
        return r.content
    def test_upload_mime_limits_csrf_and_permissions(self):
        self.assertEqual(self.c.post(self.base+"/print-assets",{},content_type="application/json",secure=True).status_code,403)
        for img,mime in [(png(fmt="JPEG"),"image/png"),("!!!!","image/png"),(png(size=(2001,2001)),"image/png"),(base64.b64encode(b"a"*81921).decode(),"image/png"),(png(),"image/svg+xml")]:
            self.assertEqual(self.upload(image=img,mime=mime).status_code,400)
        self.assertEqual(PrintAsset.objects.count(),0)
        Membership.objects.filter(user=self.a,organization=self.oa).update(role="editor")
        self.assertEqual(self.upload().status_code,403)
        self.login(self.b)
        self.assertEqual(self.c.get(self.base+"/print-assets",secure=True).status_code,404)
        self.assertEqual(self.upload().status_code,404)
    def test_image_snapshot_history_and_default(self):
        old=self.post("/invoices",self.invoice());self.assertEqual(old.status_code,201,old.content)
        old_id=old.json()["id"];old_pdf=self.pdf(old_id)
        asset=self.upload();self.assertEqual(asset.status_code,201,asset.content)
        aid=asset.json()["asset"]
        self.assertEqual(self.upload().json()["asset"],aid);self.assertEqual(PrintAsset.objects.count(),1)
        sig=self.upload("signature",png("blue"),"image/png").json()["asset"]
        new=self.post("/invoices",self.invoice(2,print_assets={"stamp":aid,"signature":sig}))
        self.assertEqual(new.status_code,201,new.content);nid=new.json()["id"]
        stamped=self.pdf(nid);self.assertIn(b"/Subtype /Image",stamped)
        self.assertNotIn(b"/Subtype /Image",old_pdf)
        self.assertEqual(self.pdf(old_id),old_pdf)
        self.assertEqual(self.upload(image=png("green")).status_code,201)
        self.assertEqual(self.post("/print-assets",dict(kind="signature",image=None,mime=None)).status_code,201)
        self.assertEqual(self.pdf(nid),stamped)
        with self.assertRaises(IntegrityError),transaction.atomic():
            InvoicePrintAssets.objects.filter(invoice_id=nid).delete()
        self.assertEqual(self.pdf(nid),stamped)
        from .models import Invoice
        from django.db.models.deletion import ProtectedError
        for query in (Invoice.objects.filter(pk=nid),type(self.oa).objects.filter(pk=self.oa.pk)):
            with self.assertRaises((ProtectedError,IntegrityError)),transaction.atomic():query.delete()
            self.assertTrue(InvoicePrintAssets.objects.filter(invoice_id=nid).exists())
            self.assertEqual(self.pdf(nid),stamped)
        self.assertEqual(self.pdf(old_id),old_pdf)
        self.assertEqual(self.post("/invoices",self.invoice(3,print_assets={"stamp":aid})).status_code,409)
        self.assertEqual(self.post("/invoices",self.invoice(3)).status_code,201)
    def test_pdf_images_geometry_and_void(self):
        from reportlab.pdfgen.canvas import Canvas
        from .classic_invoice import W,H
        stamp=self.upload(image=png("red",size=(100,100))).json()["asset"]
        signature=self.upload("signature",png("blue",size=(600,80))).json()["asset"]
        d=self.invoice(print_assets={"stamp":stamp,"signature":signature})
        d["lines"]*=100
        r=self.post("/invoices",d);self.assertEqual(r.status_code,201,r.content)
        seen=[];original=Canvas.drawImage
        def draw(c,img,x,y,w,h,**kw):
            seen.append((c.getPageNumber(),x,y,w,h))
            return original(c,img,x,y,w,h,**kw)
        nid=r.json()["id"]
        with patch.object(Canvas,"drawImage",draw):self.pdf(nid)
        self.assertEqual(len(seen),2)
        a,b=seen
        self.assertEqual(a[0],b[0]);self.assertGreater(a[0],1)
        for page,x,y,w,h in seen:
            self.assertGreaterEqual(x,33);self.assertGreaterEqual(y,60)
            self.assertGreater(w,0);self.assertGreater(h,0)
            self.assertLessEqual(x+w,W-32);self.assertLessEqual(y+h,H-30)
        self.assertLessEqual(a[1]+a[3],b[1])
        self.assertEqual(self.post("/invoices/void",{"invoice":nid}).status_code,201)
        with patch.object(Canvas,"drawImage",side_effect=AssertionError("void image")):self.pdf(nid)
    def test_selection_rejects_foreign_wrong_kind_and_late_insert(self):
        self.login(self.b)
        other=self.post("/print-assets",dict(kind="stamp",mime="image/png",image=png()),rev=0,base=f"/api/v1/orgs/{self.ob.id}").json()["asset"]
        self.login(self.a)
        own=self.upload().json()["asset"]
        for selection in ({"stamp":other},{"signature":own},{"unknown":own},{"stamp":True}):
            self.assertIn(self.post("/invoices",self.invoice(print_assets=selection)).status_code,(400,409))
        old=self.post("/invoices",self.invoice()).json()["id"]
        with self.assertRaises(IntegrityError),transaction.atomic():
            InvoicePrintAssets.objects.create(invoice_id=old,stamp_id=own)
        with self.assertRaises(IntegrityError),transaction.atomic():
            PrintAsset.objects.filter(id=own).update(png=b"changed")
    def test_draft_replacement_needs_explicit_reselect(self):
        aid=self.upload().json()["asset"]
        d=self.post("/drafts",dict(draft=None,invoice=self.invoice(print_assets={"stamp":aid}))).json()["id"]
        self.assertEqual(self.upload(image=png("blue")).status_code,201)
        self.assertEqual(self.post("/drafts/issue",{"draft":d}).status_code,409)
        self.assertEqual(self.post("/drafts",dict(draft=d,invoice=self.invoice(print_assets={}))).status_code,201)
        self.assertEqual(self.post("/drafts/issue",{"draft":d}).status_code,201)
