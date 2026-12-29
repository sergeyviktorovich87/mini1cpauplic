from django.db import IntegrityError,transaction,connection
from django.test import TestCase
from .test_realization import Realizations
from .models import CatalogItem,InvoiceLineClassification,Invoice,InvoiceDraft,InvoiceLine

class Classification(TestCase):
    def setUp(self):
        self.h=Realizations()
        self.h.setUp()
        self.goods=CatalogItem.objects.create(organization=self.h.oa,name="Деталь",unit="шт",price=10000,kind="goods",code="M-1")
        self.foreign=CatalogItem.objects.create(organization=self.h.ob,name="Деталь",unit="шт",price=10000,kind="goods",code="M-1")
    def data(self,**line):
        data=dict(party=str(self.h.pa.pk),number=None,date="2026-12-22",due="2026-12-22",vat="none",contract="Договор 1",lines=[dict(name="Деталь",unit="шт",qty=230,price=10000,**line)])
        return data
    def issue(self,**line):
        return self.h.post("/invoices",dict(expected_revision=self.h.rev(),**self.data(**line)))
    def test_kind_snapshot_and_mismatch(self):
        h=self.h
        r=self.issue(kind="goods",code="M-1",catalog_id=str(self.goods.pk));self.assertEqual(r.status_code,201,r.content)
        i=r.json()["id"]
        self.assertEqual(InvoiceLineClassification.objects.get(line__invoice_id=i).kind,"goods")
        self.goods.kind="service";self.goods.code="CHANGED";self.goods.save(update_fields=["kind","code"])
        detail=h.c.get(h.base+"/invoices/"+i,secure=True).json()
        self.assertEqual(detail["lines"][0]["kind"],"goods")
        self.assertEqual(detail["lines"][0]["code"],"M-1")
        self.assertEqual(detail["total"],2300)
        line=dict(name="Деталь",unit="шт",qty=230,price=10000,kind="service")
        r=h.post("/realizations",dict(expected_revision=h.rev(),draft=None,document=h.doc(invoice=i,lines=[line])))
        self.assertEqual(r.status_code,409,r.content)
        r=h.post("/realizations",dict(expected_revision=h.rev(),draft=None,document=h.doc(kind="upd2",invoice=i,lines=[line|{"kind":"goods"}])))
        self.assertEqual(r.status_code,201,r.content)
        with self.assertRaises(IntegrityError),transaction.atomic():
            InvoiceLineClassification.objects.filter(line__invoice_id=i).update(kind="service")
    def test_foreign_mismatch_and_legacy(self):
        h=self.h
        self.assertEqual(self.issue(kind="goods",code="M-1",catalog_id=str(self.foreign.pk)).status_code,409)
        self.assertEqual(self.issue(kind="service",code="M-1",catalog_id=str(self.goods.pk)).status_code,409)
        r=self.issue();self.assertEqual(r.status_code,201,r.content)
        self.assertFalse(InvoiceLineClassification.objects.exists())
        self.assertEqual(self.issue(kind="goods",code="not-M-1",catalog_id=str(self.goods.pk)).status_code,409)
        i=r.json()["id"]
        self.assertNotIn("kind",h.c.get(h.base+"/invoices/"+i,secure=True).json()["lines"][0])
        with self.assertRaises(IntegrityError),transaction.atomic():
            InvoiceLineClassification.objects.create(line=Invoice.objects.get(pk=i).lines.first(),kind="goods")
    def test_draft_kind_preserves_catalog_snapshot(self):
        h=self.h
        r=h.post("/drafts",dict(expected_revision=h.rev(),draft=None,invoice=self.data(kind="goods",code="M-1",catalog_id=str(self.goods.pk))))
        self.assertEqual(r.status_code,201,r.content)
        d=r.json()["id"]
        self.assertEqual(InvoiceDraft.objects.get(pk=d).data["lines"][0]["kind"],"goods")
        self.goods.archived=True;self.goods.save(update_fields=["archived"])
        r=h.post("/drafts/issue",dict(expected_revision=h.rev(),draft=d));self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(InvoiceLineClassification.objects.get(line__invoice_id=r.json()["id"]).kind,"goods")

    def test_mixed_draft_list_reopens_and_issues_exact_snapshot(self):
        h=self.h
        inv=self.data(kind="goods",code="M-1",catalog_id=str(self.goods.pk))
        inv["lines"] += [dict(name="Услуга",unit="шт",qty=1500,price=101,kind="service",code="S-1"),dict(name="Ручная позиция",unit="шт",qty=5,price=100)]
        r=h.post("/drafts",dict(expected_revision=h.rev(),draft=None,invoice=inv));self.assertEqual(r.status_code,201,r.content)
        ident=r.json()["id"];self.assertEqual(r.json()["total"],2453)
        self.goods.kind="service";self.goods.code="NEW";self.goods.save(update_fields=["kind","code"])
        r=h.c.get(h.base+"/drafts",{"month":"2026-12"},secure=True)
        self.assertEqual(r.status_code,200,r.content)
        result=r.json();self.assertEqual(result["count"],1)
        row=result["rows"][0];self.assertEqual((row["id"],row["total"]),(ident,2453))
        self.assertEqual(row["data"]["lines"],[{k:v for k,v in line.items() if k!="catalog_id"} for line in inv["lines"]])
        self.assertEqual(h.c.get(f"/api/v1/orgs/{h.ob.id}/drafts",secure=True).status_code,404)
        # Reopened snapshot permits quantity / price edits without reclassifying the old catalog item.
        reopened=row["data"];reopened["lines"][0]["qty"]=235
        r=h.post("/drafts",dict(expected_revision=h.rev(),draft=ident,invoice=reopened));self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(r.json()["total"],2503)
        r=h.c.get(h.base+"/drafts",{"month":"2026-12"},secure=True);self.assertEqual(r.status_code,200,r.content)
        self.assertEqual(r.json()["rows"][0]["total"],2503)
        r=h.post("/drafts/issue",dict(expected_revision=h.rev(),draft=ident));self.assertEqual(r.status_code,201,r.content)
        detail=h.c.get(h.base+"/invoices/"+r.json()["id"],secure=True);self.assertEqual(detail.status_code,200,detail.content)
        self.assertEqual(detail.json()["total"],2503)
        self.assertEqual([(line.get("kind"),line.get("code")) for line in detail.json()["lines"]],[("goods","M-1"),("service","S-1"),(None,None)])

    def test_draft_list_rejects_invalid_persisted_metadata(self):
        h=self.h
        inv=self.data(kind="goods",code="M-1")
        r=h.post("/drafts",dict(expected_revision=h.rev(),draft=None,invoice=inv));self.assertEqual(r.status_code,201,r.content)
        draft=InvoiceDraft.objects.get(pk=r.json()["id"])
        good=dict(draft.data["lines"][0]);numbers={k:v for k,v in good.items() if k not in ("kind","code")}
        for malformed in (good|{"extra":"x"},good|{"kind":"other"},numbers|{"code":"M-1"},numbers|{"kind":"goods"},good|{"code":"\n"}):
            draft.data["lines"]= [malformed];draft.save(update_fields=["data"])
            r=h.c.get(h.base+"/drafts",secure=True)
            self.assertEqual(r.status_code,400,r.content)
            self.assertNotIn("rows",r.json())

    def test_classification_cannot_be_transplanted_by_raw_replace(self):
        h=self.h
        r=self.issue(kind="goods",code="M-1",catalog_id=str(self.goods.pk))
        self.assertEqual(r.status_code,201,r.content)
        known=Invoice.objects.get(pk=r.json()["id"]).lines.get()
        new_invoice=Invoice.objects.create(organization=h.oa,party=h.pa,buyer_name=h.pa.name,
            number=999,year=2026,date="2026-12-22",due="2026-12-22",vat="none",total=10000,vat_total=0)
        source=InvoiceLine.objects.create(invoice=new_invoice,position=1,name="Предмет",unit="шт",qty=1000,price=10000,total=10000)
        target=InvoiceLine.objects.create(invoice=new_invoice,position=2,name="Услуга",unit="шт",qty=1000,price=10000,total=10000)
        InvoiceLineClassification.objects.create(line=target,kind="service",code="S-1")
        with connection.cursor() as cur:
            cur.execute("PRAGMA recursive_triggers");old_recursive=cur.fetchone()[0]
            cur.execute("PRAGMA recursive_triggers=OFF")
        try:
            queries=[
                ("UPDATE OR REPLACE ledger_invoiceline SET id=%s WHERE id=%s",[known.pk,source.pk]),
                ("UPDATE OR REPLACE ledger_invoiceline SET rowid=%s WHERE id=%s",[known.pk,source.pk]),
                ("UPDATE OR REPLACE ledger_invoiceline SET position=%s WHERE id=%s",[target.position,source.pk]),
                ("UPDATE ledger_invoiceline SET id=%s WHERE id=%s",[source.pk+10000,target.pk]),
                ("UPDATE ledger_invoiceline SET name='Переписано' WHERE id=%s",[target.pk]),
                ("INSERT OR REPLACE INTO ledger_invoiceline(id,invoice_id,position,name,unit,qty,price,total) SELECT %s,invoice_id,position,name,unit,qty,price,total FROM ledger_invoiceline WHERE id=%s",[known.pk,source.pk]),
                ("INSERT OR REPLACE INTO ledger_invoiceline(rowid,invoice_id,position,name,unit,qty,price,total) SELECT %s,invoice_id,position,name,unit,qty,price,total FROM ledger_invoiceline WHERE id=%s",[known.pk,source.pk]),
                ("INSERT OR REPLACE INTO ledger_invoiceline(invoice_id,position,name,unit,qty,price,total) SELECT invoice_id,position,name,unit,qty,price,total FROM ledger_invoiceline WHERE id=%s",[target.pk]),
                ("DELETE FROM ledger_invoiceline WHERE id=%s",[known.pk]),
                ("DELETE FROM ledger_invoiceline WHERE id=%s",[target.pk]),
            ]
            for sql,args in queries:
                with self.subTest(sql=sql),transaction.atomic(),self.assertRaises(IntegrityError),connection.cursor() as cur:
                    cur.execute(sql,args)
            InvoiceLine.objects.filter(pk=source.pk).update(name="Исправлено")
        finally:
            with connection.cursor() as cur:cur.execute(f"PRAGMA recursive_triggers={old_recursive}")
        self.assertEqual(InvoiceLine.objects.get(pk=known.pk).invoice_id,known.invoice_id)
        self.assertEqual(InvoiceLineClassification.objects.get(line_id=known.pk).kind,"goods")
        self.assertEqual(InvoiceLineClassification.objects.get(line_id=target.pk).kind,"service")

    def test_rollback_veto_typed_unissued_and_issued(self):
        from scripts.invoice_kind_data_guard import require_no_invoice_kind_data
        h=self.h
        raw=connection.connection
        require_no_invoice_kind_data(raw)
        legacy=h.post("/drafts",dict(expected_revision=h.rev(),draft=None,invoice=self.data()))
        self.assertEqual(legacy.status_code,201,legacy.content)
        require_no_invoice_kind_data(raw)
        typed=h.post("/drafts",dict(expected_revision=h.rev(),draft=None,invoice=self.data(kind="goods",code="M-1",catalog_id=str(self.goods.pk))))
        self.assertEqual(typed.status_code,201,typed.content)
        self.assertFalse(InvoiceLineClassification.objects.exists())
        with self.assertRaises(ValueError):
            require_no_invoice_kind_data(raw)
        d=InvoiceDraft.objects.get(pk=typed.json()["id"])
        r=h.post("/drafts/issue",dict(expected_revision=h.rev(),draft=d.pk.hex))
        self.assertEqual(r.status_code,201,r.content)
        with self.assertRaises(ValueError):
            require_no_invoice_kind_data(raw)

    def test_rollback_veto_direct_typed_issue(self):
        from scripts.invoice_kind_data_guard import require_no_invoice_kind_data
        raw=connection.connection
        r=self.issue(kind="goods",code="M-1",catalog_id=str(self.goods.pk))
        self.assertEqual(r.status_code,201,r.content)
        self.assertFalse(InvoiceDraft.objects.exists())
        with self.assertRaises(ValueError):
            require_no_invoice_kind_data(raw)
