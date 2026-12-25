"""Synthetic preview layouts, no live document; run with MINI_HOST/SECRET."""
import os,sys,subprocess,re
from pathlib import Path
import xml.etree.ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DJANGO_SETTINGS_MODULE","config.settings")
from django.core.wsgi import get_wsgi_application
get_wsgi_application()
from ledger.realization import print_preview
from ledger.finance import MAX
out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
party=dict(name="ООО Демонстрация",inn="0000000000",kpp="000000000",address="г. Учебный, тестовый адрес")
tr=dict(consignor="ООО Отправитель",consignor_address="Адрес 1",consignee="ООО Получатель",consignee_address="Адрес 2",transport="Тестовая накладная 01",other_transfer="Сопроводительный документ",received_date=None,other_receipt="",seller_responsible_name="Иванов И.И.",seller_responsible_position="Директор",buyer_responsible_name="Петров П.П.",buyer_responsible_position="Директор")
base=dict(template="realization-preview-v2",number=9,date="2026-12-22",event_date="2026-12-21",seller=party,buyer=party|{"name":"ООО Покупатель"},contract="Договор 1",invoice_reference=None,total=90850,vat="none",vat_total=0,seller_position="Директор",seller_name="Иванов И.И.",buyer_position="Директор",buyer_name="Петров П.П.",demo=True)
line=dict(name="Трос демонстрационный",unit="кг",qty=230,price=395000,total=90850,kind="goods",code="TR-23",unit_code="166")
ns="{http://www.w3.org/1999/xhtml}"
def check(d,name,expected):
 f=out/(name+".pdf");f.write_bytes(print_preview(d))
 txt=subprocess.check_output(["pdftotext","-layout",str(f),"-"],text=True)
 xml=subprocess.check_output(["pdftotext","-bbox",str(f),"-"],text=True)
 for word in expected:assert word in txt,(name,word)
 root=ET.fromstring(xml);pages=root.findall(".//"+ns+"page")
 assert pages
 for page in pages:
  w,h=float(page.attrib["width"]),float(page.attrib["height"])
  assert (w>h)==(d["kind"]=="upd2")
  for word in page.findall(".//"+ns+"word"):
   a=word.attrib
   assert 8<=float(a["xMin"])<=float(a["xMax"])<=w-8,(name,word.text,a)
   assert 5<=float(a["yMin"])<=float(a["yMax"])<=h-5,(name,word.text,a)
 return len(pages)
assert check(base|dict(kind="act",lines=[line|{"kind":"service","name":"Работы по монтажу"}]),"act-normal",["Акт выполненных","0,23","908,50","НЕ ПОДПИСАН","Договор 1"])==1
assert check(base|dict(kind="upd2",lines=[line],transfer=tr),"upd2-normal",["Статус: 2","0,23","908,50","TR-23","166","[8]","[19]","заполняет получатель","Не счёт-фактура"])==1
# Exact numeric maxima, long fields, repeated headers and final row preserved.
longlines=[line|dict(name=f"Позиция {i:03d} "+"Ш"*220,code="КОД"*10,qty=1,price=500,total=1) for i in range(1,101)]
assert check(base|dict(kind="upd2",lines=longlines,transfer=tr,total=100),"upd2-long",["Позиция 100","1,00","[19]","НЕ ПОДПИСАН"])>1
# Largest supported row total, gross amounts, no clipping.
large=line|dict(name="Большая сумма",qty=1000,price=MAX,total=MAX)
assert check(base|dict(kind="act",lines=[large|{"kind":"service"}],total=MAX),"act-limit",["9 999 999 999,99","Большая сумма"])==1
assert check(base|dict(template="realization-preview-v3",kind="act",lines=[line|{"kind":"service","name":"Работы по монтажу"}],date="2027-01-04",event_date="2026-12-31",period_from="2026-12-01",period_to="2026-12-31",location="Демо объект: 4 лифта",seller_authority="Доверенность 1",buyer_authority="Устав"),"act-period-v3",["04.01.2027","31.12.2026","01.12.2026","Доверенность 1","Демо объект: 4 лифта"])==1
print("REALIZATION_GEOMETRY_OK: A4 / landscape / all word bounds / fields / multipage / numeric max")
