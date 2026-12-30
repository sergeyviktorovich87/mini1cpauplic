"""Regression: ordinary two-row UPD must not emit a disclaimer-only page."""
import hashlib
import subprocess
import xml.etree.ElementTree as ET
from unittest.mock import patch
from django.db import IntegrityError,transaction,connection
from . import test_realization_copy as fixtures
from .models import RealizationDocument,RealizationPaper,RealizationIllustratedCopy,Movement

NOTICE="Печать на бумаге для собственноручной подписи. Электронных подписей нет. Экземпляр не подтверждает принятие до подписания."
NS={"p":"http://www.w3.org/1999/xhtml"}

class UPDFooter(fixtures.IllustratedCopy):
    def assert_geometry(self,pdf,expected=None):
        root=ET.fromstring(subprocess.check_output(["pdftotext","-bbox-layout","-","-"],input=pdf))
        pages=root.findall(".//p:page",NS)
        if expected is not None:self.assertEqual(len(pages),expected)
        for page in pages:
            width,height=float(page.attrib["width"]),float(page.attrib["height"])
            lines=page.findall(".//p:line",NS)
            items=[(" ".join(w.text or "" for w in line.findall("p:word",NS)),line) for line in lines]
            disclaimer=[(t,l) for t,l in items if t.startswith("Печать на бумаге")]
            self.assertEqual(len(disclaimer),1)
            t,n=disclaimer[0];self.assertEqual(t,NOTICE)
            box=lambda l,k:float(l.attrib[k])
            self.assertGreater(box(n,"yMin"),height-43)
            self.assertLess(box(n,"xMax"),width-32)
            page_numbers=[l for t,l in items if t.startswith("Страница")]
            self.assertEqual(len(page_numbers),1)
            self.assertLess(box(n,"yMax"),box(page_numbers[0],"yMin"))
            self.assertTrue(any("Подпись:" in t or "Наименование товара" in t or "Позиция" in t for t,l in items))
            for t,l in items:
                if l is n or t.startswith(("Страница","УПД-2 №")):continue
                self.assertLess(box(l,"yMax"),box(n,"yMin"),t)
        return len(pages)

    @patch("ledger.realization_paper.new_paper_template",side_effect=lambda kind:"realization-paper-v2" if kind=="upd2" else "realization-paper-v1")
    def test_upd_new_footer_layout_and_old_templates(self,_legacy):
        self.live()
        extra=dict(lines=[dict(name="Канат учебный",unit="кг",qty=230,price=395000,kind="goods"),dict(name="Мелкая деталь",unit="шт",qty=5,price=100,kind="goods")],seller_authority="Устав",buyer_authority="Устав",location="Учебный объект")
        # Use the old template reservation route to simulate already saved paper/copy rows.
        from . import realization_paper as renderer
        with patch.object(renderer,"new_paper_template",return_value="realization-paper-v1"):
            old=self.paper("upd2",**extra);old_later=self.paper("upd2",**extra)
        stamp=self.upload();signature=self.upload("signature","blue")
        self.assertEqual(self.select(old,{"stamp":stamp,"signature":signature}).status_code,201)
        legacy_paper=self.get(old,"/paper").content
        legacy_copy=self.get(old,"/copy").content
        i=self.paper("upd2",**extra)
        row=RealizationPaper.objects.get(document_id=i)
        self.assertEqual(row.template,"realization-paper-v2")
        paper=self.get(i,"/paper").content
        self.assert_geometry(paper,1)
        self.assertEqual(hashlib.sha256(paper).hexdigest(),row.digest)
        self.assertEqual(self.select(i,{"stamp":stamp,"signature":signature}).status_code,201)
        copy=self.get(i,"/copy").content;self.assert_geometry(copy)
        self.assertIn("КОПИЯ С ИЗОБРАЖЕНИЯМИ",subprocess.check_output(["pdftotext","-","-"],input=copy).decode())
        self.assertEqual(RealizationIllustratedCopy.objects.get(paper=row).template,"realization-copy-v2")
        self.assertEqual(self.get(old,"/paper").content,legacy_paper)
        # Even a paper without a copy must not be overwritten via SQLite REPLACE.
        historical=RealizationPaper.objects.get(document_id=old_later)
        with self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as cur:
            cur.execute("INSERT OR REPLACE INTO ledger_realizationpaper(id,document_id,template,digest,created_at) SELECT id,document_id,template,%s,created_at FROM ledger_realizationpaper WHERE id=%s",["0"*64,historical.pk])
        historic_pdf=self.get(old_later,"/paper").content
        self.assertEqual(hashlib.sha256(historic_pdf).hexdigest(),historical.digest)
        with self.assertRaises(IntegrityError),transaction.atomic():
            RealizationIllustratedCopy.objects.create(paper=historical,stamp_id=stamp,template="realization-copy-v2",digest="0"*64)
        self.assertEqual(self.get(old,"/copy").content,legacy_copy)
        self.assertEqual(self.select(old_later,{"stamp":stamp}).status_code,201)
        self.assertEqual(RealizationIllustratedCopy.objects.get(paper__document_id=old_later).template,"realization-copy-v1")
        self.assertEqual(RealizationPaper.objects.get(document_id=self.paper("act")).template,"realization-paper-v1")
        self.assertEqual(Movement.objects.count(),0)

    @patch("ledger.realization_paper.new_paper_template",side_effect=lambda kind:"realization-paper-v2" if kind=="upd2" else "realization-paper-v1")
    def test_long_upd_geometry_and_version_pair(self,_legacy):
        self.live();stamp=self.upload();signature=self.upload("signature","blue")
        lines=[dict(name=f"Позиция {n:03d} — "+("Учебный материал "*9).strip(),unit="кг",qty=230,price=395000,kind="goods") for n in range(1,101)]
        i=self.paper("upd2",lines=lines)
        row=RealizationPaper.objects.get(document_id=i)
        with self.assertRaises(IntegrityError),transaction.atomic():
            RealizationIllustratedCopy.objects.create(paper=row,stamp_id=stamp,template="realization-copy-v1",digest="0"*64)
        self.assertEqual(self.select(i,{"stamp":stamp,"signature":signature}).status_code,201)
        for path in ("/paper","/copy"):
            r=self.get(i,path);self.assertEqual(r.status_code,200)
            self.assertGreater(self.assert_geometry(r.content),2)
            text=subprocess.check_output(["pdftotext","-layout","-","-"],input=r.content).decode()
            for n in range(1,101):self.assertIn(f"Позиция {n:03d}",text)
        act=self.prepare("act")
        with self.assertRaises(IntegrityError),transaction.atomic():
            RealizationPaper.objects.create(document_id=act,template="realization-paper-v2",digest="0"*64)

    def test_prepared_document_replace_guard_for_both_paper_templates(self):
        from uuid import uuid4
        from django.utils import timezone
        from . import realization_paper as renderer
        self.live()
        line=dict(name="Канат",unit="кг",qty=230,price=395000)
        for template in ("realization-paper-v1","realization-paper-v2"):
            today=timezone.localdate().isoformat()
            # Exact API-created linked original, with no graphical copy.
            r=self.c.post(f"/api/v1/orgs/{self.oa.pk}/invoices",dict(expected_revision=self.rev(),party=str(self.pa.pk),number=None,date=today,due=today,vat="none",contract="Договор 1",lines=[line]),content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=self.c.cookies["csrftoken"].value,HTTP_IDEMPOTENCY_KEY=str(uuid4()))
            self.assertEqual(r.status_code,201,r.content);invoice=r.json()["id"]
            with patch.object(renderer,"new_paper_template",return_value=template):
                i=self.paper("upd2",invoice=invoice,lines=[dict(line,kind="goods")])
            row=RealizationDocument.objects.get(pk=i);paper=RealizationPaper.objects.get(document=row)
            before=self.get(i,"/paper").content;self.assertEqual(hashlib.sha256(before).hexdigest(),paper.digest)
            with connection.cursor() as cur:
                cur.execute("PRAGMA recursive_triggers");old_recursive=cur.fetchone()[0]
                cur.execute("PRAGMA recursive_triggers=OFF")
            cols="id,kind,status,number,date,year,data,created_at,finalized_at,invoice_id,organization_id,party_id"
            draft="kind,'draft',NULL,date,year,data,created_at,NULL,invoice_id,organization_id,party_id"
            try:
                # The same public ID and implicit rowid are separate SQLite unique keys.
                for keys,values,args in (("id","id",[]),("rowid,id","rowid,%s",[uuid4().hex])):
                    rest=cols.removeprefix("id,")
                    with self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as cur:
                        cur.execute(f"INSERT OR REPLACE INTO ledger_realizationdocument ({keys},{rest}) SELECT {values},{draft} FROM ledger_realizationdocument WHERE id=%s",args+[row.pk.hex])
                # A legal new draft must still be possible. It may have the same invoice
                # at SQL level before finalize; partial unique index applies to prepared.
                fake=uuid4().hex
                with connection.cursor() as cur:
                    cur.execute(f"INSERT INTO ledger_realizationdocument ({cols}) SELECT %s,{draft} FROM ledger_realizationdocument WHERE id=%s",[fake,row.pk.hex])
                    cur.execute("SELECT rowid FROM ledger_realizationdocument WHERE id=%s",[row.pk.hex]);rowid=cur.fetchone()[0]
                attempts=[
                    ("UPDATE OR REPLACE ledger_realizationdocument SET rowid=%s WHERE id=%s",[rowid,fake]),
                    ("UPDATE OR REPLACE ledger_realizationdocument SET status='prepared',finalized_at=created_at,number=%s,invoice_id=NULL WHERE id=%s",[row.number,fake]),
                    ("UPDATE OR REPLACE ledger_realizationdocument SET status='prepared',finalized_at=created_at,number=%s WHERE id=%s",[row.number+999,fake]),
                ]
                for sql,args in attempts:
                    with self.assertRaises(IntegrityError),transaction.atomic(),connection.cursor() as cur:cur.execute(sql,args)
                with connection.cursor() as cur:
                    cur.execute("DELETE FROM ledger_realizationdocument WHERE id=%s",[fake])
            finally:
                with connection.cursor() as cur:cur.execute(f"PRAGMA recursive_triggers={old_recursive}")
            self.assertEqual(RealizationDocument.objects.get(pk=i).data,row.data)
            self.assertEqual(self.get(i,"/paper").content,before)
            self.assertEqual(RealizationPaper.objects.get(document_id=i).digest,paper.digest)
        self.assertEqual(Movement.objects.count(),0)
