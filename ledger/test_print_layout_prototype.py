from copy import deepcopy
from unittest.mock import patch
from django.test import SimpleTestCase, TestCase
from django.db import IntegrityError, transaction
from reportlab.pdfgen.canvas import Canvas
from .finance import Reject
from .print_layout import GEOMETRIES, default_layout, canonical, layout_digest, placement, preview_pdf, activate_version, reset_version
from .models import PrintLayoutVersion, OrganizationProfile, Membership
from .tests import setup_org

class GeometryTest(SimpleTestCase):
    def test_strict_coordinates(self):
        for form in GEOMETRIES:
            data=default_layout(form)
            self.assertEqual(data,canonical(form,data))
            for invalid in [True,1.5,float("nan"),-1,0,10**12]:
                probe=deepcopy(data);probe["stamp"]["w"]=invalid
                with self.assertRaises(Reject):canonical(form,probe)
            probe=deepcopy(data);probe["stamp"]=probe["signature"].copy()
            with self.assertRaises(Reject):canonical(form,probe)
            with self.assertRaises(Reject):canonical(form,{})
            with self.assertRaises(Reject):canonical(form,data|{"other":{}})
        with self.assertRaises(Reject):canonical("statement",{})
    def test_fitted_rectangles(self):
        for form,(_, (pw,ph), (W,H),_) in GEOMETRIES.items():
            data=default_layout(form)
            for k,raw in data.items():
                for size in [(600,30),(30,600),(300,300)]:
                    x,y,w,h=placement(form,data,k,size)
                    self.assertAlmostEqual(w/h,size[0]/size[1])
                    self.assertGreaterEqual(x+1e-8,raw["x"]*W/pw)
                    self.assertLessEqual(x+w,(raw["x"]+raw["w"])*W/pw+1e-8)
                    self.assertGreaterEqual(y+1e-8,H-(raw["y"]+raw["h"])*H/ph)
                    self.assertLessEqual(y+h,H-raw["y"]*H/ph+1e-8)
    def test_synthetic_preview_is_deterministic_and_single_page(self):
        for form in GEOMETRIES:
            data=default_layout(form); calls=[]; orig=Canvas.drawImage
            def draw(c,img,x,y,w,h,**kwargs):
                calls.append((c.getPageNumber(),x,y,w,h));return orig(c,img,x,y,w,h,**kwargs)
            with patch.object(Canvas,"drawImage",draw):
                pdf=preview_pdf(form,data)
            self.assertEqual(len(calls),2);self.assertEqual({i[0] for i in calls},{1})
            self.assertEqual(pdf,preview_pdf(form,data));self.assertTrue(pdf.startswith(b"%PDF-"))
            self.assertEqual(layout_digest(form,data),layout_digest(form,dict(reversed(list(data.items())))))

class VersionTest(TestCase):
    def setUp(self):
        self.a,self.b,self.oa,self.ob=setup_org()
        for o in (self.oa,self.ob):
            OrganizationProfile.objects.filter(organization=o).update(demo=False)
    def test_scoped_version_activation_and_reset(self):
        first=reset_version(self.oa,self.a,"invoice")
        self.assertEqual(reset_version(self.oa,self.a,"invoice").id,first.id)
        act=reset_version(self.oa,self.a,"act-copy")
        other=reset_version(self.ob,self.b,"invoice")
        payload=default_layout("invoice");payload["stamp"]["x"]+=50
        changed=activate_version(self.oa,self.a,"invoice",payload)
        self.assertNotEqual(first.pk,changed.pk)
        first.refresh_from_db();self.assertFalse(first.active)
        act.refresh_from_db();other.refresh_from_db();self.assertTrue(act.active and other.active)
        self.assertEqual(reset_version(self.oa,self.a,"invoice").id,first.id)
        changed.refresh_from_db();self.assertFalse(changed.active)
        self.assertEqual(changed.payload,payload)
        with self.assertRaises(Reject):reset_version(self.oa,self.b,"invoice")
        Membership.objects.filter(user=self.a,organization=self.oa).update(role="editor")
        with self.assertRaises(Reject):reset_version(self.oa,self.a,"invoice")
    def test_immutable_version(self):
        p=reset_version(self.oa,self.a,"invoice")
        for kwargs in ({"form":"act-copy"},{"payload":{}},{"digest":"0"*64},{"organization":self.ob}):
            with self.assertRaises(IntegrityError),transaction.atomic():
                PrintLayoutVersion.objects.filter(id=p.id).update(**kwargs)
        with self.assertRaises(IntegrityError),transaction.atomic():p.delete()
        p.refresh_from_db();self.assertEqual(p.payload,default_layout("invoice"))

class LayoutApiTest(TestCase):
    def setUp(self):
        from django.test import Client
        self.a,self.b,self.oa,self.ob=setup_org()
        OrganizationProfile.objects.filter(organization=self.oa).update(demo=False)
        self.c=Client(enforce_csrf_checks=True)
        self.c.force_login(self.a)
        self.c.get("/api/v1/session",secure=True)
        self.base=f"/api/v1/orgs/{self.oa.id}/print-layouts"
    def post(self,data,key=None):
        from uuid import uuid4
        return self.c.post(self.base,data,content_type="application/json",secure=True,
            HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=self.c.cookies["csrftoken"].value,
            HTTP_IDEMPOTENCY_KEY=str(key or uuid4()),HTTP_X_MINI_ACTOR=str(self.a.pk))
    def test_owner_preview_save_idempotence_and_isolation(self):
        from uuid import uuid4
        import json
        got=self.c.get(self.base,secure=True);self.assertEqual(got.status_code,200)
        state=got.json();self.assertTrue(state["issuance_enabled"])
        self.assertEqual(set(state["forms"]),set(GEOMETRIES))
        q={"form":"invoice","payload":json.dumps(default_layout("invoice")),"revision":0}
        pdf=self.c.get(self.base+"/preview",q,secure=True)
        self.assertEqual(pdf.status_code,200,pdf.content[:100]);self.assertEqual(pdf["Content-Type"],"application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF-"))
        self.assertEqual(PrintLayoutVersion.objects.count(),0)
        data={"form":"invoice","payload":default_layout("invoice"),"expected_revision":0};key=uuid4()
        r=self.post(data,key);self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(self.post(data,key).status_code,200)
        self.assertEqual(self.post(data).status_code,409)
        self.assertEqual(self.c.get(self.base+"/preview",q,secure=True).status_code,409)
        self.assertEqual(PrintLayoutVersion.objects.count(),1)
        self.assertEqual(self.c.get(self.base,secure=True).json()["forms"]["invoice"]["layout"],r.json()["layout"])
        self.assertEqual(self.c.get(f"/api/v1/orgs/{self.ob.id}/print-layouts",secure=True).status_code,404)
        Membership.objects.filter(user=self.a,organization=self.oa).update(role="editor")
        self.assertEqual(self.c.get(self.base,secure=True).status_code,403)
        self.assertEqual(self.post(data,key).status_code,403)
        self.assertEqual(self.c.get(self.base+"/preview",q|{"revision":1},secure=True).status_code,403)
    def test_rejects_bad_geometry_and_demo_without_mutation(self):
        import json
        payload=default_layout("invoice");payload["stamp"]["x"]=-1
        data={"form":"invoice","payload":payload,"expected_revision":0}
        self.assertEqual(self.post(data).status_code,400)
        for raw in (json.dumps(payload),'{"stamp":{},"stamp":{}}','x'*513):
            self.assertEqual(self.c.get(self.base+"/preview",{"form":"invoice","payload":raw,"revision":0},secure=True).status_code,400)
        self.oa.refresh_from_db();self.assertEqual(self.oa.revision,0)
        self.assertFalse(PrintLayoutVersion.objects.exists())
        OrganizationProfile.objects.filter(organization=self.oa).update(demo=True)
        self.assertEqual(self.c.get(self.base,secure=True).status_code,409)
        self.assertEqual(self.post(data|{"payload":default_layout("invoice")}).status_code,409)

class CapacityTest(TestCase):
    def setUp(self):
        self.a,self.b,self.oa,self.ob=setup_org()
        OrganizationProfile.objects.filter(organization=self.oa).update(demo=False)
    def custom(self,i):
        data=default_layout("invoice")
        data["stamp"]["x"]+=i%100+1;data["stamp"]["y"]+=i//100
        return data
    def test_limit_with_default_initially_absent(self):
        for i in range(199):activate_version(self.oa,self.a,"invoice",self.custom(i))
        with self.assertRaises(Reject):activate_version(self.oa,self.a,"invoice",self.custom(199))
        self.assertEqual(PrintLayoutVersion.objects.count(),199)
        reset=reset_version(self.oa,self.a,"invoice")
        self.assertEqual(PrintLayoutVersion.objects.count(),200)
        self.assertEqual(reset_version(self.oa,self.a,"invoice").id,reset.id)
        with self.assertRaises(Reject):activate_version(self.oa,self.a,"invoice",self.custom(199))
        self.assertEqual(PrintLayoutVersion.objects.get(active=True).id,reset.id)
    def test_limit_with_default_initially_present(self):
        reset=reset_version(self.oa,self.a,"invoice")
        for i in range(199):activate_version(self.oa,self.a,"invoice",self.custom(i))
        with self.assertRaises(Reject):activate_version(self.oa,self.a,"invoice",self.custom(199))
        self.assertEqual(PrintLayoutVersion.objects.count(),200)
        self.assertEqual(reset_version(self.oa,self.a,"invoice").id,reset.id)
        self.assertEqual(PrintLayoutVersion.objects.get(active=True).id,reset.id)
