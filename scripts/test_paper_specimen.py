"""Isolated synthetic paper specimen acceptance; no server routes or live DB."""
import os,sys,subprocess,xml.etree.ElementTree as ET
from datetime import date
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DJANGO_SETTINGS_MODULE","config.settings")
from django.core.wsgi import get_wsgi_application
get_wsgi_application()
from ledger.realization_paper import print_paper_specimen,TEMPLATE
from ledger.realization import print_preview
from ledger.finance import Reject,MAX
# Fixed synthetic scenario date, never overrides a live clock.
clock=patch("django.utils.timezone.localdate",return_value=date(2027,1,4));clock.start()
out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
seller=dict(name="ООО «Демо Лифт»",inn="0000000000",kpp="000000000",address="г. Учебный, ул. Демонстрационная, 1",bank="",bic="",acc="",corr="",vat="none",days=0,sign="")
buyer=dict(name="ООО «Демо УК»",inn="0000000000",kpp="000000000",address="г. Учебный, ул. Демонстрационная, 2",phone="",email="",contract="")
base=dict(party="11111111-1111-4111-8111-111111111111",invoice=None,template=TEMPLATE,number=1,date="2027-01-04",event_date="2026-12-31",seller=seller,buyer=buyer,contract="Договор ТО № Д-01 от 01.12.2026",invoice_reference=None,total=4067830,vat="none",vat_total=0,seller_position="Директор",seller_name="Демо Иванов И.И.",seller_authority="Устав",buyer_position="Представитель заказчика",buyer_name="Демо Петров П.П.",buyer_authority="Доверенность № ДЕМО-1",demo=True,period_from="2026-12-01",period_to="2026-12-31",location="г. Учебный, ул. Образцовая, 12 (4 лифта)")
service=dict(name="Техническое обслуживание 4 лифтов за декабрь 2026 г.",unit="усл.",qty=1000,price=4067830,total=4067830,kind="service",code="TO-4",unit_code="")
goods=dict(name="Канат демонстрационный",unit="кг",qty=230,price=395000,total=90850,kind="goods",code="TR-23",unit_code="166")
tr=dict(consignor=seller["name"],consignor_address=seller["address"],consignee=buyer["name"],consignee_address=buyer["address"],transport="Самовывоз; демонстрационная накладная Д-1",other_transfer="",received_date=None,other_receipt="",seller_responsible_name=base["seller_name"],seller_responsible_position=base["seller_position"],buyer_responsible_name=base["buyer_name"],buyer_responsible_position=base["buyer_position"])
act=base|dict(kind="act",lines=[service]);upd=base|dict(kind="upd2",lines=[goods],transfer=tr,contract="Договор поставки № Д-02",date="2026-12-22",event_date="2026-12-22",period_from=None,period_to=None,location="Склад покупателя: г. Учебный, ул. Демонстрационная, 2",total=90850)
ns="{http://www.w3.org/1999/xhtml}"
def check(d,name,expected):
    f=out/(name+".pdf");f.write_bytes(print_paper_specimen(d));txt=subprocess.check_output(["pdftotext","-layout",str(f),"-"],text=True);xml=subprocess.check_output(["pdftotext","-bbox",str(f),"-"],text=True)
    for e in expected:assert e in txt,(name,e)
    pages=ET.fromstring(xml).findall(".//"+ns+"page");assert pages
    # Every page has source title/number, stable specimen ID and n/N; no standalone
    # sheet can be mistaken for another document (ID is not an electronic signature).
    import hashlib,json
    ident=hashlib.sha256(json.dumps(d,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()[:12].upper()
    short=("УПД-2" if d["kind"]=="upd2" else "Акт работ")+" № "+str(d["number"])
    for i,chunk in enumerate(txt.split("\f")[:len(pages)],1):
        assert short in chunk and ident in chunk and f"Страница {i} из {len(pages)}" in chunk,(name,i)
    for page in pages:
        w,h=float(page.attrib["width"]),float(page.attrib["height"]);assert (w>h)==(d["kind"]=="upd2")
        for word in page.findall(".//"+ns+"word"):
            a=word.attrib;assert 7<=float(a["xMin"])<=float(a["xMax"])<=w-7,(name,word.text,a);assert 5<=float(a["yMin"])<=float(a["yMax"])<=h-5,(name,word.text,a)
    return len(pages)
assert check(act,"Mini1C-AKT-paper-DEMO",["40 678,30","01.12.2026","31.12.2026","04.01.2027","Доверенность № ДЕМО-1","Сведения о приёмке","НЕ ДЛЯ УЧЁТА","Дата подписи:"])==1
assert check(upd|dict(buyer_position="",buyer_name="",buyer_authority="",transfer=tr|dict(received_date="2026-12-23",buyer_responsible_name="",buyer_responsible_position="")),"Mini1C-UPD2-paper-DEMO",["Статус: 2","Не счёт-фактура","0,23","908,50","TR-23","166","[8]","[19]","НЕ ДЛЯ УЧЁТА","Дата получения [16]: 23.12.2026","ФИО: ___________________"])==1
assert check(upd|dict(lines=[goods|dict(name=f"Позиция {i:03d} "+"Ш"*220,qty=1,price=500,total=1) for i in range(1,101)],total=100),"upd2-long",["Позиция 100","1,00","[19]"])>1
assert check(act|dict(lines=[service|dict(price=MAX,total=MAX)],total=MAX),"act-max",["9 999 999 999,99"])==1
bad=[act|dict(demo=False),act|dict(template="realization-preview-v3"),act|dict(seller_authority="   "),
     act|dict(lines=[service|dict(total=4067831)],total=4067831),act|dict(lines=[service|dict(qty=-1)]),
     act|dict(vat="99",vat_total=1),act|dict(period_from="2026-12-31",period_to="2026-12-01"),
     act|dict(number=True),act|dict(seller=seller|dict(name="")),act|dict(seller_name="   "),
     act|dict(buyer_name="   "),act|dict(event_date="2027-01-05"),act|dict(date="2027-01-05"),
     act|dict(vat_total=1),act|dict(lines=[service|dict(qty=True)]),act|dict(lines=[service|dict(kind="goods")]),
     upd|dict(transfer=tr|dict(received_date="2026-12-20")),upd|dict(lines=[goods|dict(unit_code="ABC")]),
     act|dict(invoice_reference=dict(number=1,date="2026-12-02")),act|dict(period_from=None),
     act|dict(seller=buyer),act|dict(extra="unexpected"),act|dict(lines=[service|dict(name=" x")])]
for candidate in bad:
    try:print_paper_specimen(candidate);raise AssertionError("unsafe paper rendered")
    except Reject:pass
# Known receipt is printed exactly, unknown identities are blank rather than forged.
assert check(upd|dict(transfer=tr|dict(received_date="2026-12-23")),"upd2-known-receipt",["Дата получения [16]: 23.12.2026"])==1
assert check(upd|dict(buyer_position="",buyer_name="",buyer_authority="",transfer=tr|dict(buyer_responsible_name="",buyer_responsible_position="")),"upd2-unknown-buyer",["Получил / принял [15]","Должность:","ФИО:","Полномочия: __________________","Дата получения [16]:"])==1
assert check(act|dict(vat="22",vat_total=(2*act["total"]*22+122)//244),"act-vat",["В том числе НДС 22%","40 678,30"])==1
assert check(upd|dict(vat="22",vat_total=(2*upd["total"]*22+122)//244),"upd2-vat",["В том числе НДС 22%","908,50"])==1
# Both orientations: long fields, multi-page row bounds, and maximum accepted money.
long_act=[service|dict(name=f"Услуга {i:03d} "+"Ш"*220,qty=1,price=500,total=1) for i in range(1,101)]
assert check(act|dict(lines=long_act,total=100,seller_authority="А"*190,buyer_authority="Б"*190,location="О"*190),"act-long",["Услуга 100","1,00","Полномочия:"])>1
assert check(upd|dict(lines=[goods|dict(qty=1000,price=MAX,total=MAX)],total=MAX),"upd2-max",["9 999 999 999,99"])==1
long_tr=tr|{k:"Т"*190 for k in ("consignor","consignor_address","consignee","consignee_address","transport","other_transfer","other_receipt","seller_responsible_name","seller_responsible_position","buyer_responsible_name","buyer_responsible_position")}
assert check(upd|dict(transfer=long_tr,seller_authority="А"*190,buyer_authority="Б"*190,seller_name="И"*90,buyer_position="Д"*90),"upd2-long-fields",["[19]","[13]","[18]"])>=1
assert check(act|dict(seller_authority="",buyer_authority=""),"act-unknown-authority",["Полномочия: ___________________"])==1
assert check(act|dict(buyer_name="",buyer_position="",buyer_authority=""),"act-unknown-buyer",["ФИО: ___________________","Должность: ___________________","Полномочия: ___________________"])==1
# Historical gross rate is selected by actual event, not plan date.
assert check(act|dict(event_date="2025-12-31",date="2026-01-02",period_from=None,period_to=None,vat="20",vat_total=(2*act["total"]*20+120)//240),"act-rate-2025",["В том числе НДС 20%"])==1
for candidate in (act|dict(vat="20",vat_total=(2*act["total"]*20+120)//240),act|dict(event_date="2025-12-31",date="2026-01-02",period_from=None,period_to=None,vat="22",vat_total=(2*act["total"]*22+122)//244)):
    try:print_paper_specimen(candidate);raise AssertionError("wrong-year VAT rendered")
    except Reject:pass
# Existing dispatcher still rejects the new candidate; no activation/relabeling.
try:print_preview(act);raise AssertionError("new paper accidentally routed")
except Reject:pass
clock.stop()
print("PAPER_SPECIMEN_OK: two one-page formats, geometry, multipage, immutable old dispatcher, demo-only")
