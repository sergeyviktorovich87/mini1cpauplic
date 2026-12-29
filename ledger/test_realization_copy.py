import hashlib,subprocess
from io import BytesIO
from uuid import uuid4
from PIL import Image
from django.db import IntegrityError,transaction,connection
from django.db.models.deletion import ProtectedError
from django.utils import timezone
from . import test_realization_paper as base
from .test_stamp_assets import acct,number,png
from .models import OrganizationProfile,PartyDetails,Membership,Movement,Operation,RealizationDocument,RealizationPaper,RealizationIllustratedCopy,PrintAsset

class IllustratedCopy(base.Paper):
    def live(self):
        for org in (self.oa,self.ob):
            pr=OrganizationProfile.objects.get(organization=org);bic="123456789"
            pr.demo=False;pr.data.update(inn=number("123456789",[2,4,10,3,5,9,4,6,8]),kpp="123456789",bank="Синтетический банк",bic=bic,acc=acct(bic,"1234567890123456789"),corr=acct(bic,"1234567890123456789",True));pr.save()
        pd=PartyDetails.objects.get(party=self.pa);pd.data["inn"]=number("987654321",[2,4,10,3,5,9,4,6,8]);pd.save()
    def upload(self,kind="stamp",color="red",size=(96,48),other=False):
        org=self.ob if other else self.oa
        response=self.c.post(f"/api/v1/orgs/{org.id}/print-assets",dict(expected_revision=type(org).objects.get(pk=org.pk).revision,kind=kind,mime="image/png",image=png(color,size)),content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=self.c.cookies["csrftoken"].value,HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(response.status_code,201,response.content)
        return response.json()["asset"]
    def paper(self,kind="act",**extra):
        i=self.prepare(kind,**extra)
        self.assertEqual(self.post("/paper",{"document":i}).status_code,201)
        return i
    def select(self,i,assets,**kw):
        return self.post("/copy",{"document":i,"print_assets":assets},**kw)
    def test_graphical_copy_both_forms_geometry_original_and_rotation(self):
        self.live();stamp=self.upload(size=(100,100));signature=self.upload("signature","blue",size=(300,45))
        saved=[]
        for kind in ("act","upd2"):
            i=self.paper(kind);original=self.get(i,"/paper").content
            d=RealizationDocument.objects.get(pk=i).data
            self.assertEqual(self.get(i,"/copy").status_code,404)
            self.assertEqual(self.get(i,"").json()["copy_assets"],{"stamp":stamp,"signature":signature})
            rev=self.rev();n=Operation.objects.count()
            self.assertEqual(self.select(i,{}).status_code,400);self.assertEqual(self.rev(),rev)
            key=uuid4()
            res=self.select(i,{"stamp":stamp,"signature":signature},key=key,rev=rev)
            self.assertEqual(res.status_code,201,res.content)
            self.assertEqual(self.select(i,{"stamp":stamp,"signature":signature},key=key,rev=rev).status_code,200)
            self.assertEqual(self.select(i,{"stamp":stamp}).status_code,409)
            self.assertEqual(self.rev(),rev+1);self.assertEqual(Operation.objects.count(),n+1)
            self.assertEqual(self.get(i,"/paper").content,original)
            self.assertEqual(RealizationDocument.objects.get(pk=i).data,d)
            copy=self.get(i,"/copy");self.assertEqual(copy.status_code,200);self.assertEqual(copy["Cache-Control"],"private, no-store")
            self.assertEqual(copy.content,self.get(i,"/copy").content)
            txt=subprocess.check_output(["pdftotext","-layout","-","-"],input=copy.content).decode()
            self.assertIn("КОПИЯ С ИЗОБРАЖЕНИЯМИ",txt);self.assertIn("НЕ ПОДПИСАНА",txt)
            self.assertIn("Изображение печати",txt);self.assertIn("Изображение подписи",txt)
            self.assertIn("Подпись: ________________________",txt)
            info=subprocess.check_output(["pdfinfo","-"],input=copy.content).decode()
            pages=int(next(line.split(":")[1] for line in info.splitlines() if line.startswith("Pages:")))
            found={"red":[],"blue":[]}
            for page in range(1,pages+1):
                pixels=subprocess.check_output(["pdftoppm","-r","72","-f",str(page),"-l",str(page),"-singlefile","-png","-"],input=copy.content)
                image=Image.open(BytesIO(pixels)).convert("RGB")
                for color in ("red","blue"):
                    pts=[]
                    for index,pixel in enumerate(image.getdata()):
                        r,g,b=pixel
                        if (r>220 and g<40 and b<40 if color=="red" else b>220 and g<40 and r<40):
                            pts.append((index%image.width,index//image.width))
                    if pts:
                        self.assertGreater(len(pts),100,color)
                        self.assertLess(max(x for x,y in pts),image.width/2)
                        self.assertGreater(min(x for x,y in pts),30)
                        self.assertLess(max(y for x,y in pts),image.height-25)
                        found[color].append(page)
            self.assertEqual(len(found["red"]),1,found)
            self.assertEqual(found["red"],found["blue"])
            saved.append((i,original,copy.content))
        self.upload(color="green");self.upload("signature","yellow")
        for i,original,copy in saved:
            self.assertEqual(self.get(i,"/paper").content,original)
            self.assertEqual(self.get(i,"/copy").content,copy)
            row=RealizationIllustratedCopy.objects.get(paper__document_id=i)
            self.assertEqual(row.digest,hashlib.sha256(copy).hexdigest())
            self.assertTrue(self.get(i,"").json()["copy_ready"])
            with self.assertRaises(IntegrityError),transaction.atomic():RealizationIllustratedCopy.objects.filter(pk=row.pk).update(digest="0"*64)
            with self.assertRaises(IntegrityError),transaction.atomic():RealizationIllustratedCopy.objects.filter(pk=row.pk).delete()
        with self.assertRaises(ProtectedError),transaction.atomic():PrintAsset.objects.filter(pk=stamp).delete()
        self.assertEqual(Movement.objects.count(),0)
    def test_scope_stale_single_image_and_direct_sql_guards(self):
        i=self.paper();self.live()
        stamp=self.upload()
        self.assertEqual(self.select(i,{"stamp":stamp}).status_code,409) # frozen demo
        i=self.paper()
        self.c.force_login(self.b);self.c.get("/api/v1/session",secure=True)
        other=self.upload(other=True)
        self.assertEqual(self.select(i,{"stamp":other}).status_code,404)
        self.c.force_login(self.a);self.c.get("/api/v1/session",secure=True)
        rev=self.rev()
        for assets in ({"stamp":other},{"signature":stamp}):
            self.assertEqual(self.select(i,assets).status_code,409)
        self.assertEqual(self.rev(),rev)
        paper=RealizationPaper.objects.get(document_id=i)
        with self.assertRaises(IntegrityError),transaction.atomic():
            RealizationIllustratedCopy.objects.create(paper=paper,stamp_id=other,template="realization-copy-v1",digest="0"*64)
        with self.assertRaises(IntegrityError),transaction.atomic():
            RealizationIllustratedCopy.objects.create(paper=paper,signature_id=stamp,template="realization-copy-v1",digest="0"*64)
        new=self.upload(color="green")
        rev=self.rev();self.assertEqual(self.select(i,{"stamp":stamp}).status_code,409);self.assertEqual(self.rev(),rev)
        with self.assertRaises(IntegrityError),transaction.atomic():
            RealizationIllustratedCopy.objects.create(paper=paper,stamp_id=stamp,template="realization-copy-v1",digest="0"*64)
        Membership.objects.create(organization=self.oa,user=self.b,role="viewer")
        self.c.force_login(self.b);self.c.get("/api/v1/session",secure=True)
        self.assertEqual(self.select(i,{"stamp":new}).status_code,403)
        self.assertNotIn("copy_assets",self.get(i,"").json())
        self.c.force_login(self.a);self.c.get("/api/v1/session",secure=True)
        self.assertEqual(self.select(i,{"stamp":new}).status_code,201)
        self.assertEqual(RealizationIllustratedCopy.objects.get(paper=paper).signature_id,None)
        self.c.force_login(self.b);self.c.get("/api/v1/session",secure=True)
        self.assertEqual(self.get(i,"/copy").status_code,403)
        self.assertEqual(Movement.objects.count(),0)

    def test_raw_replace_frozen_copy_and_references(self):
        self.live(); stamp=self.upload(); i=self.paper()
        original=self.get(i,"/paper").content
        self.assertEqual(self.select(i,{"stamp":stamp}).status_code,201)
        row=RealizationIllustratedCopy.objects.get(paper__document_id=i)
        copy=self.get(i,"/copy").content; old=row.stamp.png
        # Deliberately test connections with SQLite's default disabled
        # recursive triggers: INSERT OR REPLACE bypasses DELETE triggers.
        with connection.cursor() as c:
            c.execute("PRAGMA recursive_triggers")
            previous=c.fetchone()[0]
            c.execute("PRAGMA recursive_triggers=OFF")
            try:
                for sql,args in (
                    ("INSERT OR REPLACE INTO ledger_realizationillustratedcopy (id,paper_id,stamp_id,signature_id,template,digest,created_at) SELECT id,paper_id,stamp_id,signature_id,template,%s,created_at FROM ledger_realizationillustratedcopy WHERE id=%s",["0"*64,row.id]),
                    ("INSERT OR REPLACE INTO ledger_realizationillustratedcopy (paper_id,stamp_id,signature_id,template,digest,created_at) SELECT paper_id,stamp_id,signature_id,template,%s,created_at FROM ledger_realizationillustratedcopy WHERE id=%s",["0"*64,row.id]),
                    ("INSERT OR REPLACE INTO ledger_printasset (id,kind,digest,png,active,created_at,organization_id) SELECT id,kind,%s,%s,active,created_at,organization_id FROM ledger_printasset WHERE id=%s",["0"*64,b"different bytes",row.stamp_id.hex]),
                    ("INSERT OR REPLACE INTO ledger_realizationpaper (id,template,digest,created_at,document_id) SELECT id,template,%s,created_at,document_id FROM ledger_realizationpaper WHERE id=%s",["0"*64,row.paper_id]),
                    ("INSERT OR REPLACE INTO ledger_realizationdocument (id,kind,status,number,date,year,data,created_at,finalized_at,invoice_id,organization_id,party_id) SELECT id,kind,'draft',NULL,date,year,data,created_at,NULL,invoice_id,organization_id,party_id FROM ledger_realizationdocument WHERE id=%s",[row.paper.document_id.hex]),
                ):
                    with self.assertRaises(IntegrityError),transaction.atomic():c.execute(sql,args)
            finally:
                c.execute("PRAGMA recursive_triggers="+str(previous))
        row.refresh_from_db();self.assertEqual(row.stamp.png,old)
        self.assertEqual(self.get(i,"/copy").content,copy)
        self.assertEqual(self.get(i,"/paper").content,original)
        self.assertEqual(RealizationDocument.objects.get(pk=i).status,"prepared")
        self.assertEqual(Movement.objects.count(),0)
        # Ordinary rotations and new copies remain valid.
        self.upload(color="green")
        self.assertEqual(self.get(i,"/copy").content,copy)

    def test_detail_rechecks_cached_session_before_copy_metadata(self):
        from django.test import RequestFactory
        from django.contrib.sessions.models import Session
        from .models import PasskeyAccount,Passkey
        from .realization import detail
        from uuid import UUID
        self.live();stamp=self.upload();i=self.paper();rev=self.rev()
        def cached(actor=None):
            kwargs={} if actor is None else {"HTTP_X_MINI_ACTOR":str(actor)}
            req=RequestFactory().get(self.base+"/"+i,secure=True,**kwargs)
            req.user=self.a;req.session=self.c.session;req.session.get("_auth_user_id")
            return req
        # Optional actor header stays optional for existing API clients; reject
        # mismatches if supplied. Session must be current at the locked read.
        for actor in (None,self.a.pk):
            response=detail(cached(actor),self.oa.pk,UUID(i))
            self.assertEqual(response.status_code,200)
            self.assertIn(stamp.encode(),response.content)
        req=cached(self.a.pk)
        Session.objects.filter(session_key=req.session.session_key).delete()
        response=detail(req,self.oa.pk,UUID(i));self.assertEqual(response.status_code,401)
        self.assertNotIn(stamp.encode(),response.content)
        self.c.force_login(self.a)
        response=detail(cached(self.b.pk),self.oa.pk,UUID(i));self.assertEqual(response.status_code,401)
        self.assertNotIn(stamp.encode(),response.content)
        account=PasskeyAccount.objects.create(user=self.a)
        key=Passkey.objects.create(account=account,credential_id=b"copy-detail-synth",public_key=b"synth",label="test")
        session=self.c.session;session["mini_passkey_id"]=str(key.pk);session.save()
        req=cached(self.a.pk);Passkey.objects.filter(pk=key.pk).update(revoked=True)
        response=detail(req,self.oa.pk,UUID(i));self.assertEqual(response.status_code,401)
        self.assertNotIn(stamp.encode(),response.content)
        self.assertEqual(self.rev(),rev)
        self.assertFalse(RealizationIllustratedCopy.objects.exists())
