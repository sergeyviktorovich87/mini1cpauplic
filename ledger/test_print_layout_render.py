from datetime import date
from io import BytesIO
from unittest.mock import patch
from PIL import Image
from django.test import SimpleTestCase
from reportlab.pdfgen.canvas import Canvas
from .finance import Reject
from .print_layout import default_layout,GEOMETRIES,placement
from .print_layout_render import inspect_invoice,render_invoice,inspect_copy,render_copy

def sample(color,size):
    o=BytesIO();Image.new("RGB",size,color).save(o,format="PNG");return o.getvalue()
IMAGES={"stamp":sample("red",(96,96)),"signature":sample("blue",(144,42))}

def save_proof(name,pdf):
    # Test fixture only; no real records are used by these tests.
    import os
    from pathlib import Path
    if os.environ.get("MINI_LAYOUT_PROOF_DIR"):
        (Path(os.environ["MINI_LAYOUT_PROOF_DIR"])/name).write_bytes(pdf)

def captured(render):
    seen=[]; original=Canvas.drawImage
    def draw(c,img,x,y,w,h,**kwargs):
        seen.append((c.getPageNumber(),x,y,w,h));return original(c,img,x,y,w,h,**kwargs)
    with patch.object(Canvas,"drawImage",draw):pdf=render()
    return pdf,seen

class InvoiceLayoutRender(SimpleTestCase):
    def make_doc(self,n):
        return dict(number=1,date=date(2026,1,1),due=date(2026,1,1),status="issued",demo=False,seller={"name":"ООО Образец","inn":"1234567890","address":"Город","bank":"Банк","sign":"Руководитель"},buyer={"name":"Покупатель","address":"Город"},contract="Договор",vat="none",total=n*100,vat_total=0,paid=0,lines=[dict(name="Работа",unit="шт",qty=1000,price=100,total=100)]*n,note="",print_assets=IMAGES)
    def test_exact_rectangles_payment_variants_and_void(self):
        for n in (1,100):
            d=self.make_doc(n);layout=default_layout("invoice")
            plan=inspect_invoice(d,layout)
            for paid in (0,1,d["total"]):
                pdf,rects=captured(lambda:render_invoice(d|{"paid":paid},layout,plan["extra_page"]))
                self.assertEqual(len(rects),2);self.assertEqual(rects[0][0],rects[1][0])
                if paid==0:save_proof(f"invoice-{n}-rows-custom.pdf",pdf)
                for kind,actual in zip(("signature","stamp"),rects):
                    imsize=(144,42) if kind=="signature" else (96,96)
                    self.assertEqual(actual[1:],placement("invoice",layout,kind,imsize))
            self.assertEqual(captured(lambda:render_invoice(d|{"status":"void"},layout,plan["extra_page"]))[1],[])
    def test_overlap_needs_explicit_page(self):
        d=self.make_doc(1);d["note"]="Описание "*2000
        # Search deterministic long but valid-print fixture: allow explicit
        # page only if actual last sheet overlap is observed.
        observed=False
        for n in range(10,95):
            d=self.make_doc(n);layout=default_layout("invoice")
            plan=inspect_invoice(d,layout)
            if plan["extra_page"]:
                observed=True
                # at least one payment state conflicts
                errors=0
                for paid in (0,1,d["total"]):
                    try:render_invoice(d|{"paid":paid},layout,False)
                    except Reject:errors+=1
                self.assertGreater(errors,0)
                self.assertEqual(len(captured(lambda:render_invoice(d,layout,True))[1]),2)
                break
        self.assertTrue(observed)

from .test_realization_copy import IllustratedCopy
from .models import RealizationPaper
from .realization import paper_snapshot

class CopyRender(IllustratedCopy):
    def test_custom_layout_render_measure_and_preserve_original(self):
        self.live()
        for kind in ("act","upd2"):
            ident=self.paper(kind);original=self.get(ident,"/paper").content
            row=RealizationPaper.objects.get(document_id=ident)
            d=paper_snapshot(row.document,row.template);form="act-copy" if kind=="act" else "upd2-copy"
            layout=default_layout(form);plan=inspect_copy(d,IMAGES,layout)
            if plan["extra_page"]:
                with self.assertRaises(Reject):render_copy(d,IMAGES,layout,False)
            pdf,rects=captured(lambda:render_copy(d,IMAGES,layout,plan["extra_page"]))
            self.assertEqual(len(rects),2)
            for k,actual in zip(("signature","stamp"),rects):self.assertEqual(actual[1:],placement(form,layout,k,(144,42) if k=="signature" else (96,96)))
            self.assertEqual(pdf,render_copy(d,IMAGES,layout,plan["extra_page"]))
            save_proof(f"{kind}-custom-copy.pdf",pdf)
            self.assertEqual(original,self.get(ident,"/paper").content)

from .test_stamp_assets import StampAssetsTest
from .print_layout import reset_version,activate_version
from .models import Invoice,InvoiceLayoutSnapshot,CopyLayoutSnapshot,DocumentSequence
from uuid import uuid4

class InvoiceLayoutIssue(StampAssetsTest):
    def test_explicit_preview_issue_preservation(self):
        old=self.post("/invoices",self.invoice());self.assertEqual(old.status_code,201,old.content)
        old_id=old.json()["id"];old_pdf=self.pdf(old_id)
        stamp=self.upload().json()["asset"];sig=self.upload("signature").json()["asset"]
        layout=reset_version(self.oa,self.a,"invoice")
        body=self.invoice(None,print_assets={"stamp":stamp,"signature":sig})
        prior=list(DocumentSequence.objects.values_list("high_water",flat=True))
        plan=self.post("/print-layouts/document-preflight",{"form":"invoice","layout":str(layout.pk),"invoice":body})
        self.assertEqual(plan.status_code,200,plan.content);plan=plan.json()
        self.assertEqual(prior,list(DocumentSequence.objects.values_list("high_water",flat=True)))
        self.assertEqual(Invoice.objects.count(),1)
        selection={k:plan[k] for k in ("layout","token","extra_page")}
        for wrong in (selection|{"token":"0"*64},selection|{"extra_page":not selection["extra_page"]}):
            self.assertEqual(self.post("/invoices",body|{"print_layout":wrong}).status_code,409)
        self.assertEqual(prior,list(DocumentSequence.objects.values_list("high_water",flat=True)))
        r=self.post("/invoices",body|{"print_layout":selection})
        self.assertEqual(r.status_code,201,r.content);i=r.json()["id"];pdf=self.pdf(i)
        saved=InvoiceLayoutSnapshot.objects.get(assets__invoice_id=i)
        self.assertEqual(saved.layout_id,layout.id)
        self.assertEqual(Invoice.objects.get(pk=i).print_meta.template,"invoice-v4-custom")
        self.upload(image=__import__("ledger.test_stamp_assets",fromlist=["png"]).png("green"))
        changed=default_layout("invoice");changed["stamp"]["x"]+=50
        activate_version(self.oa,self.a,"invoice",changed)
        self.assertEqual(self.pdf(i),pdf);self.assertEqual(self.pdf(old_id),old_pdf)
        self.assertEqual(self.post("/invoices",body|{"print_layout":selection}).status_code,409)

    def test_explicit_saved_draft_confirmation(self):
        stamp=self.upload().json()["asset"]
        layout=reset_version(self.oa,self.a,"invoice")
        body=self.invoice(None,print_assets={"stamp":stamp})
        d=self.post("/drafts",{"draft":None,"invoice":body});self.assertEqual(d.status_code,201,d.content)
        from .models import InvoiceDraft
        draft=InvoiceDraft.objects.get(pk=d.json()["id"])
        plan=self.post("/print-layouts/document-preflight",{"form":"invoice","layout":str(layout.pk),"invoice":draft.data,"draft":str(draft.pk)})
        self.assertEqual(plan.status_code,200,plan.content)
        choice={k:plan.json()[k] for k in ("layout","token","extra_page")}
        r=self.post("/drafts/issue",{"draft":str(draft.pk),"print_layout":choice})
        self.assertEqual(r.status_code,201,r.content)
        self.assertTrue(InvoiceLayoutSnapshot.objects.filter(assets__invoice_id=r.json()["id"]).exists())

class CopyLayoutIssue(IllustratedCopy):
    def test_explicit_copy_preflight_original_and_saved_copy(self):
        self.live();stamp=self.upload();signature=self.upload("signature","blue")
        for kind in ("act","upd2"):
            ident=self.paper(kind);original=self.get(ident,"/paper").content
            form="act-copy" if kind=="act" else "upd2-copy"
            layout=reset_version(self.oa,self.a,form)
            selected={"stamp":stamp,"signature":signature}
            path=f"/api/v1/orgs/{self.oa.id}/print-layouts/document-preflight"
            rev=self.rev()
            r=self.c.post(path,dict(expected_revision=rev,form=form,layout=str(layout.id),document=ident,print_assets=selected),content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=self.c.cookies["csrftoken"].value)
            self.assertEqual(r.status_code,200,r.content);self.assertEqual(self.rev(),rev)
            selection={k:r.json()[k] for k in ("layout","token","extra_page")}
            wrong=self.post("/copy",{"document":ident,"print_assets":selected,"print_layout":selection|{"token":"0"*64}})
            self.assertEqual(wrong.status_code,409,wrong.content);self.assertEqual(self.rev(),rev)
            result=self.post("/copy",{"document":ident,"print_assets":selected,"print_layout":selection})
            self.assertEqual(result.status_code,201,result.content)
            copy=self.get(ident,"/copy");self.assertEqual(copy.status_code,200,copy.content[:100])
            self.assertEqual(copy.content,self.get(ident,"/copy").content)
            self.assertEqual(original,self.get(ident,"/paper").content)
            self.assertEqual(CopyLayoutSnapshot.objects.get(copy__paper__document_id=ident).layout_id,layout.id)
            changed=default_layout(form);changed["stamp"]["x"]+=20
            activate_version(self.oa,self.a,form,changed)
            self.assertEqual(copy.content,self.get(ident,"/copy").content)
            self.assertEqual(original,self.get(ident,"/paper").content)
