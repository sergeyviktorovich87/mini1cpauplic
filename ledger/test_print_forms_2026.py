import hashlib,subprocess
from unittest.mock import patch
from .test_realization_paper import Paper
from .test_statement_documents import StatementDocuments
from .models import RealizationPaper,StatementDocument,Movement

def text(pdf):
    return subprocess.check_output(["pdftotext","-layout","-","-"],input=pdf).decode()

class ApprovedPaper(Paper):
    def test_distinct_templates_and_geometry(self):
        for kind,template in (("act","realization-paper-v3"),("upd2","realization-paper-v4")):
            i=self.prepare(kind)
            self.assertEqual(self.post("/paper",{"document":i}).status_code,201)
            p=self.get(i,"/paper")
            self.assertEqual(p.status_code,200)
            self.assertEqual(RealizationPaper.objects.get(document_id=i).template,template)
            s=text(p.content);self.assertIn("0,23",s);self.assertIn("908,50",s)
            self.assertIn("М.П.",s);self.assertEqual(len([x for x in s.split("\f") if x.strip()]),1)
            if kind=="upd2":
                for marker in ("(5б)","1б","10а","[10]","[19]","Статус: 2"):self.assertIn(marker,s)
            else:
                for marker in ("Исполнитель","Заказчик","Основание","Сумма прописью"):self.assertIn(marker,s)
            self.assertEqual(p.content,self.get(i,"/paper").content)
    def test_long_rows_repeated_header(self):
        i=self.prepare("upd2",lines=[dict(name=f"Позиция {n:03} "+("длинное наименование "*9).strip(),unit="кг",qty=230,price=395000,kind="goods") for n in range(1,81)])
        self.assertEqual(self.post("/paper",{"document":i}).status_code,201)
        p=self.get(i,"/paper");self.assertEqual(p.status_code,200)
        s=text(p.content)
        self.assertGreater(len([x for x in s.split("\f") if x.strip()]),2)
        for n in range(1,81):self.assertIn(f"Позиция {n:03}",s)
        self.assertGreaterEqual(s.count("1б"),2)
    def test_old_paper_stays_identical(self):
        with patch("ledger.realization_paper.new_paper_template",return_value="realization-paper-v2"):
            i=self.prepare("upd2");self.assertEqual(self.post("/paper",{"document":i}).status_code,201)
        old=self.get(i,"/paper").content
        self.assertNotIn("(5б)",text(old))
        self.assertEqual(hashlib.sha256(old).hexdigest(),RealizationPaper.objects.get(document_id=i).digest)
        self.assertEqual(old,self.get(i,"/paper").content)

class ApprovedStatement(StatementDocuments):
    def test_new_reconciliation_layout_no_recipient_fabrication(self):
        Movement.objects.create(party=self.pa,kind="sale",date=self.date,value=20000,reference="SyntheticSale")
        Movement.objects.create(party=self.pa,kind="pay",date=self.date,value=7000,reference="SyntheticPay")
        r=self.post("/statement-documents",self.act(),0)
        self.assertEqual(r.status_code,201);i=r.json()["id"]
        self.assertEqual(StatementDocument.objects.get(id=i).template,"statement-v2")
        pdf=self.c.get(self.base+"/statement-documents/"+i+"/pdf",{"revision":1},secure=True)
        self.assertEqual(pdf.status_code,200)
        s=text(pdf.content)
        self.assertIn("Сальдо начальное",s);self.assertIn("Обороты за период",s)
        self.assertEqual(s.count("SyntheticSale"),1);self.assertEqual(s.count("SyntheticPay"),1)
        self.assertIn("130,00",s)

    def test_existing_saved_v1_pdf_is_preserved(self):
        from reportlab import rl_config
        from .pdf import statement_document
        from django.utils import timezone
        from .finance import statement_snapshot
        day=timezone.localdate()
        d=statement_snapshot(self.oa,self.pa,day,day,"",export=True)
        d.pop("revision");d.pop("page")
        d.update(seller=self.oa.name,buyer=self.pa.name,contract="",demo=True,to=day.isoformat())
        d["from"]=day.isoformat()
        doc=StatementDocument.objects.create(organization=self.oa,party=self.pa,date=day,year=day.year,number=1,data=d,template="statement-v1")
        with patch.object(rl_config,"invariant",1):
            old=statement_document(d|{"number":1,"document_date":day.isoformat()})
            got=self.c.get(self.base+"/statement-documents/"+str(doc.id)+"/pdf",{"revision":0},secure=True)
            self.assertEqual(got.status_code,200)
            self.assertEqual(got.content,old)
            self.assertNotIn("Сальдо начальное",text(got.content))

from django.test import SimpleTestCase
class ExactNewWords(SimpleTestCase):
    def test_trillion_and_max_aggregate_exact(self):
        from .print_forms_2026 import amount_words_v2
        from .finance import MAX_AGGREGATE,Reject
        from .pdf import amount_words
        for n in (0,1,102,1111,200001,2100000,999999999999):
            self.assertEqual(amount_words_v2(n),amount_words(n))
        self.assertEqual(amount_words_v2(100000000000000),"Один триллион рублей 00 копеек")
        self.assertEqual(amount_words_v2(MAX_AGGREGATE),"Девяносто триллионов семьдесят один миллиард девятьсот девяносто два миллиона пятьсот сорок семь тысяч четыреста девять рублей 90 копеек")
        for bad in (-1,MAX_AGGREGATE+1,True,0.5):
            with self.assertRaises(Reject):amount_words_v2(bad)
    def test_statement_huge_positive_negative_and_max(self):
        from .print_forms_2026 import statement_document_v2,amount_words_v2
        from .finance import MAX_AGGREGATE
        from .pdf import money
        for n in (100000000000000,-100000000000000,MAX_AGGREGATE,-MAX_AGGREGATE):
            d={"seller":"Synthetic seller","buyer":"Synthetic buyer","from":"2026-12-01","to":"2026-12-29","contract":"","start":n,"end":n,"debit":0,"credit":0,"rows":[],"demo":True}
            s=" ".join(text(statement_document_v2(d)).split())
            self.assertIn(money(abs(n)),s)
            self.assertIn(amount_words_v2(abs(n)),s)
            self.assertIn("Задолженность "+("Synthetic buyer в пользу Synthetic seller" if n>0 else "Synthetic seller в пользу Synthetic buyer"),s)
