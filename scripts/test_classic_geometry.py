import os,sys,subprocess,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DJANGO_SETTINGS_MODULE","config.settings")
from django.core.wsgi import get_wsgi_application
get_wsgi_application()
from ledger.pdf import invoice_document
p=Path(sys.argv[1]);p.mkdir(parents=True,exist_ok=True)
d={"number":51,"date":"2026-11-04","due":"2026-11-14","status":"issued","demo":True,"seller":{"name":"ИП Демонстрационный Алексей Иванович","inn":"000000000000","kpp":"","address":"000000, Тестовая область, г. Учебный, ул Примерная, д. 00, кв. 00","bank":"ДЕМОНСТРАЦИОННЫЙ БАНК г. Учебный","bic":"000000000","acc":"00000000000000000000","corr":"00000000000000000000","sign":"Д. А. Исполнитель"},"buyer":{"name":"ООО «ДЕМОНСТРАЦИОННЫЙ ЗАСТРОЙЩИК УЧЕБНОГО ОБЪЕКТА»","address":"000000, Учебная область, г. Тестовый, ул. Демонстрационная, дом 00, офис 0","inn":"0000000000","kpp":"000000000"},"contract":"№ 00-ДЕМО от 01.08.2026","vat":"none","total":2100000,"vat_total":0,"paid":0,"lines":[{"name":"Аварийно-восстановительное обслуживание лифтов по адресу: Многоквартирный жилой дом со встроенными нежилыми помещениями (учебный объект) и подземной автостоянкой (условная очередь) за октябрь 2026 г.","unit":"шт","qty":3000,"price":700000,"total":2100000}],"note":""}
f=p/"1c-exact-demo.pdf";f.write_bytes(invoice_document(d))
xml=subprocess.check_output(["pdftotext","-bbox",str(f),"-"],text=True)
import xml.etree.ElementTree as ET
root=ET.fromstring(xml);ns="{http://www.w3.org/1999/xhtml}"
page=root.find(".//"+ns+"page");assert page is not None
words=page.findall(".//"+ns+"word")
def point(word,x,y,tolerance=3):
    w=next(q for q in words if q.text==word)
    assert abs(float(w.attrib["xMin"])-x)<=tolerance,(word,w.attrib)
    assert abs(float(w.attrib["yMin"])-y)<=tolerance,(word,w.attrib)
point("БИК",303.5,50.9)
point("Счет",37,143.7)
point("Поставщик",35.8,177.3)
point("Покупатель",35.8,209.1)
point("Основание:",35.8,252.6)
point("Товары",120.7,272.6)
assert "Двадцать" in xml
assert abs(float(page.attrib["width"])-595.32)<.1
# Long valid multi-line memo and signer are preserved, not clipped.
long=d|{"note":"Тест\n"*95+"КОНЕЦ","seller":d["seller"]|{"sign":"Ш"*90}}
f=p/"1c-long-memo.pdf";f.write_bytes(invoice_document(long))
txt=subprocess.check_output(["pdftotext","-layout",str(f),"-"],text=True)
assert "КОНЕЦ" in txt and txt.count("Ш")>=90 and "Предприниматель" in txt
print("CLASSIC_GEOMETRY_OK: A4 / bank / heading / parties / basis / item header / long memo and signer")
